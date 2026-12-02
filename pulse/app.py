import hashlib
import hmac
import os
import secrets
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from threading import Event, Thread

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from .db import Account, Base, Login, Report, Session, Watch, engine, now
from .ingest import collect, timestamp
from .intelligence import official_documents, generate, matches, retrieve, trends, verification
from .reports import briefing, pdf
from .sectors import worker
from .db import SectorRefresh

@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    stop = Event()
    if engine.dialect.name == "postgresql":
        Thread(target=worker, args=(stop,), daemon=True, name="daily-sector-news").start()
    try:
        yield
    finally:
        stop.set()

app = FastAPI(title="Morning Pulse AI",lifespan=lifespan)
if os.getenv("FRONTEND_ORIGIN"):
    app.add_middleware(CORSMiddleware,allow_origins=[os.environ["FRONTEND_ORIGIN"]],allow_methods=["GET","POST","DELETE"],allow_headers=["Content-Type"])

def session():
    with Session() as db:
        yield db

@app.get("/api/sector-updates")
def sector_updates(db=Depends(session)):
    return {s.topic: {"updated":s.succeeded, "failed":bool(s.error)} for s in db.scalars(select(SectorRefresh))}

def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()

def current(pulse_session: str = Cookie(default=""), db=Depends(session)):
    login = db.get(Login,token_hash(pulse_session))
    if not login or timestamp(login.expires)<=now():
        raise HTTPException(401,"Sign in to continue.")
    return db.get(Account,login.user_id)

class Credentials(BaseModel):
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$",max_length=254)
    password: str = Field(min_length=8,max_length=256)

def password(value,salt):
    return hashlib.scrypt(value.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()

def issue(user, response, db):
    token = secrets.token_urlsafe(32)
    db.add(Login(token=token_hash(token),user_id=user.id,expires=now()+timedelta(days=7)))
    db.commit()
    response.set_cookie("pulse_session",token,httponly=True,samesite="strict",secure=os.getenv("COOKIE_SECURE")=="1",max_age=604800)
    return {"email":user.email}

@app.post("/api/register")
def register(data:Credentials,response:Response,db=Depends(session)):
    salt = secrets.token_hex(16)
    user = Account(email=data.email.casefold(),password=salt+":"+password(data.password,salt))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409,"This email already has an account.")
    return issue(user,response,db)

@app.post("/api/login")
def login(data:Credentials,response:Response,db=Depends(session)):
    user = db.scalar(select(Account).filter_by(email=data.email.casefold()))
    salt,digest = user.password.split(":") if user else ("00"*16,"")
    if not hmac.compare_digest(password(data.password,salt),digest):
        raise HTTPException(401,"Email or password is incorrect.")
    return issue(user,response,db)

@app.post("/api/logout")
def logout(response:Response,pulse_session:str=Cookie(default=""),db=Depends(session)):
    db.execute(delete(Login).where(Login.token==token_hash(pulse_session)))
    db.commit()
    response.delete_cookie("pulse_session")
    return {"signed_out":True}

@app.get("/api/me")
def me(user=Depends(current)):
    return {"email":user.email}

class Topic(BaseModel):
    term: str = Field(min_length=1,max_length=160,pattern=r"\S")

@app.get("/api/watchlist")
def watchlist(user=Depends(current),db=Depends(session)):
    return [{"id":w.id,"term":w.term} for w in db.scalars(select(Watch).filter_by(user_id=user.id).order_by(Watch.term))]

@app.post("/api/watchlist")
def add(data:Topic,user=Depends(current),db=Depends(session)):
    db.add(Watch(user_id=user.id,term=data.term.strip().casefold()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return watchlist(user,db)

@app.delete("/api/watchlist/{item}")
def remove(item:int,user=Depends(current),db=Depends(session)):
    db.execute(delete(Watch).filter_by(id=item,user_id=user.id))
    db.commit()
    return watchlist(user,db)

@app.post("/api/collect")
def refresh(data:Topic,user=Depends(current),db=Depends(session)):
    return collect(db,data.term)

@app.get("/api/documents")
def library(q:str="",kind:str="",db=Depends(session)):
    rows = official_documents(db)
    return [dict(r,verification=verification(r,rows)) for r in rows if matches(r,q) and (not kind or r["kind"]==kind)]

@app.get("/api/trends")
def activity(q:str="",days:int=Query(7,ge=1,le=90),db=Depends(session)):
    return trends([r for r in official_documents(db) if matches(r,q)],days)

class Question(BaseModel):
    question: str = Field(min_length=2,max_length=1000)
    k: int = Field(5,ge=1,le=20)
    alpha: float = Field(.5,ge=0,le=1)
    domain: str = Field("",max_length=100)
    verify: bool = True
    timeline: bool = True

@app.post("/api/ask")
def ask(data:Question,user=Depends(current),db=Depends(session)):
    rows = official_documents(db)
    try:
        evidence = retrieve([r for r in rows if matches(r,data.domain)],data.question,data.k,data.alpha)
    except Exception as exc:
        raise HTTPException(503,"Retrieval model unavailable. Check the configured models and their downloads.") from exc
    evidence = [dict(r,verification=verification(r,rows)) for r in evidence]
    try:
        status,claims = generate(data.question,[r for r in evidence if not r["verification"]["warnings"]])
    except Exception:
        status,claims = "Generation unavailable. Retrieved evidence is available.",[]
    return dict(status=status,claims=claims,evidence=evidence,
                timeline=sorted(evidence,key=lambda r:r["date"]) if data.timeline else [],
                verification=[r["verification"] for r in evidence] if data.verify else [])

def daily(db,user,days):
    terms = [w["term"] for w in watchlist(user,db)]
    return dict(briefing(official_documents(db),terms,days), official_publishers_only=True)

@app.get("/api/report")
def report(days:int=Query(1,ge=1,le=7),user=Depends(current),db=Depends(session)):
    saved = db.scalar(select(Report).filter_by(user_id=user.id,day=now().date().isoformat())) if days==1 else None
    data = saved.payload if saved and saved.payload.get("official_publishers_only") else daily(db,user,days)
    return Response(pdf(data),media_type="application/pdf",headers={"Content-Disposition":'attachment; filename="morning-pulse-briefing.pdf"'})

if Path("dist").is_dir():
    app.mount("/",StaticFiles(directory="dist",html=True),name="dashboard")

