import os
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()
engine = create_engine(os.getenv("DATABASE_URL", "postgresql+psycopg2://localhost/morning_pulse"), pool_pre_ping=True)
Session = sessionmaker(bind=engine, expire_on_commit=False)

def now():
    return datetime.now(timezone.utc)

class Account(Base):
    __tablename__ = "accounts"
    id = Column(Integer, primary_key=True)
    email = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False)

class Login(Base):
    __tablename__ = "sessions"
    token = Column(String, primary_key=True)
    user_id = Column(ForeignKey("accounts.id"), nullable=False)
    expires = Column(DateTime(timezone=True), nullable=False)

class Watch(Base):
    __tablename__ = "watchlist"
    id = Column(Integer, primary_key=True)
    user_id = Column(ForeignKey("accounts.id"), nullable=False)
    term = Column(String, nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "term"),)

class Source(Base):
    __tablename__ = "sources"
    id = Column(Integer, primary_key=True)
    host = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    __table_args__ = (UniqueConstraint("host", "kind"),)

class Company(Base):
    __tablename__ = "companies"
    name = Column(String, primary_key=True)
    aliases = Column(JSON, nullable=False)
    cik = Column(String)

class Cluster(Base):
    __tablename__ = "clusters"
    id = Column(Integer, primary_key=True)
    title = Column(Text, nullable=False)

class Document(Base):
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True)
    title = Column(Text, nullable=False)
    body = Column(Text, nullable=False)
    url = Column(Text, nullable=False, unique=True)
    digest = Column(String, nullable=False, index=True)
    published = Column(DateTime(timezone=True), nullable=False, index=True)
    source_id = Column(ForeignKey("sources.id"), nullable=False)
    cluster_id = Column(ForeignKey("clusters.id"), nullable=False, index=True)
    entities = Column(JSON, nullable=False)
    events = Column(JSON, nullable=False)
    sentiment = Column(String, nullable=False)
    details = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint("source_id", "digest"),)

class Report(Base):
    __tablename__ = "reports"
    id = Column(Integer, primary_key=True)
    user_id = Column(ForeignKey("accounts.id"), nullable=False)
    day = Column(String, nullable=False)
    payload = Column(JSON, nullable=False)
    __table_args__ = (UniqueConstraint("user_id", "day"),)

class SectorRefresh(Base):
    __tablename__ = "sector_refresh"
    topic = Column(String, primary_key=True)
    attempted = Column(DateTime(timezone=True), nullable=False)
    succeeded = Column(DateTime(timezone=True))
    error = Column(String)

