import json
from datetime import timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from pulse import app as api, intelligence as intel
from pulse.db import Base, now
from pulse.ingest import store_record
from pulse.reports import briefing, pdf

@pytest.fixture
def database():
    engine = create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine,expire_on_commit=False)
    engine.dispose()

def article(host="example.org", path="release", **kwargs):
    return dict({"title":"Test company launches a product","body":"Test company launches a product in its research unit.",
                 "published":now()-timedelta(hours=3),"url":f"https://{host}/{path}","kind":"Official Company","host":host},**kwargs)

def test_storage_and_story_counts(database):
    with database() as db:
        assert store_record(db,article())
        assert not store_record(db,article(path="release?utm_source=x"))
        assert not store_record(db,article(path="mirror"))
        assert store_record(db,article("example.net",kind="GDELT"))
        db.commit()
        rows = intel.documents(db)
        assert len(rows)==2 and rows[0]["cluster"]==rows[1]["cluster"]
        assert intel.trends(rows)[0]["current"]==1
        assert all(intel.verification(r,rows)["status"]!="Corroborating coverage" for r in rows)
        with pytest.raises(ValueError):
            store_record(db,article(published=now()+timedelta(days=1)))

def test_sector_feed_runs_before_queries_and_catches_up(database, monkeypatch):
    from pulse import sectors
    from pulse.db import SectorRefresh
    from datetime import datetime, timezone
    calls = []
    def source(client, spec):
        calls.append(spec["url"])
        yield article(details={"date_basis":"Feed timestamp"})
    monkeypatch.setattr(sectors, "feed", source)
    day = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
    sector = {"topic":"clinical", "feed":"https://example.org/rss"}
    with database() as db:
        for clock in (day, day + timedelta(minutes=5), day + timedelta(days=2)):
            sectors.refresh_sector(db, None, sector, clock)
        assert len(calls) == 2
        rows = intel.documents(db)
        assert len(rows) == 1 and intel.matches(rows[0], "clinical")
        assert db.get(SectorRefresh, "clinical").error is None

def test_official_news_requires_original_publisher(database):
    fed = "https://www.federalreserve.gov/feeds/press_all.xml"
    with database() as db:
        store_record(db, article("www.federalreserve.gov", kind="Research/Industry", details={"feed":fed}))
        store_record(db, article("www.federalreserve.gov.example.org", details={"feed":fed}))
        store_record(db, article("example.org", kind="GDELT"))
        store_record(db, article("www.sec.gov", path="Archives/edgar/data/1/123/filing.htm", kind="SEC EDGAR"))
        assert {r["kind"] for r in intel.official_documents(db)} == {"Official Agency","SEC EDGAR"}
        assert len(intel.official_documents(db)) == 2

def test_grounding_and_pdf(database, monkeypatch):
    monkeypatch.delenv("LLM_ENDPOINT",raising=False)
    with database() as db:
        store_record(db,article())
        rows=intel.documents(db)
        report=briefing(rows,[],1)
        assert report["claims"]==[]
        assert rows[0]["url"] in PdfReader(BytesIO(pdf(report))).pages[0].extract_text()
        assert not briefing(rows,["absent"],1)["evidence"]
        monkeypatch.setenv("LLM_ENDPOINT","https://example.invalid")
        monkeypatch.setenv("LLM_MODEL","test")
        class Stub:
            def raise_for_status(self): pass
            def json(self):
                claims=[{"id":rows[0]["id"],"quote":"Invented result"},{"id":rows[0]["id"],"quote":rows[0]["title"]},{"id":999,"quote":"Missing citation"}]
                return {"choices":[{"message":{"content":json.dumps({"claims":claims})}}]}
        monkeypatch.setattr(intel.httpx,"post",lambda *a,**k:Stub())
        assert intel.generate("What launched?",rows)[1]==[{"text":rows[0]["title"],"id":rows[0]["id"]}]

def test_accounts_watchlists_and_empty_evidence(database,monkeypatch):
    monkeypatch.setattr(api,"engine",database.kw["bind"])
    def dependency():
        with database() as db:
            yield db
    api.app.dependency_overrides[api.session]=dependency
    try:
        with TestClient(api.app) as c:
            assert c.get("/api/documents").json()==[]
            assert c.get("/api/report").status_code==401
            credentials={"email":"test@example.org","password":"testing-pass"}
            assert c.post("/api/register",json=credentials).status_code==200
            assert c.post("/api/watchlist",json={"term":"research"}).json()[0]["term"]=="research"
            assert c.post("/api/ask",json={"question":"Any research?"}).json()["status"]=="Insufficient evidence"
            assert c.get("/api/report").content.startswith(b"%PDF")
            c.post("/api/logout")
            assert c.get("/api/me").status_code==401
            assert c.post("/api/login",json=credentials).status_code==200
            c.post("/api/logout")
            c.post("/api/register",json=dict(credentials,email="second@example.org"))
            assert c.get("/api/watchlist").json()==[]
            assert c.delete("/api/watchlist/1").json()==[]
            c.post("/api/logout")
            c.post("/api/login",json=credentials)
            assert len(c.get("/api/watchlist").json())==1
    finally:
        api.app.dependency_overrides.clear()

