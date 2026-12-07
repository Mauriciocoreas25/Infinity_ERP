import os
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings


def _normalize_database_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]

    # En Supabase exigimos SSL si no viene explícito en la cadena
    if "supabase." in url and "sslmode=" not in url:
        parsed = urlparse(url)
        query = dict(parse_qsl(parsed.query))
        query["sslmode"] = "require"
        url = urlunparse(parsed._replace(query=urlencode(query)))
    return url


DB_URL = _normalize_database_url(settings.DATABASE_URL)
connect_args: dict = {}
engine_kwargs: dict = {"pool_pre_ping": True}

if DB_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
elif os.getenv("VERCEL") == "1":
    # En Vercel Serverless + Supabase Transaction Pooler (puerto 6543) evitamos mantener conexiones abiertas
    engine_kwargs["poolclass"] = NullPool
else:
    engine_kwargs["pool_recycle"] = 1800

engine = create_engine(DB_URL, connect_args=connect_args, **engine_kwargs)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
