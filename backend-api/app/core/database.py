import os
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Query, Session, sessionmaker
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


def ensure_schema_upgrades() -> None:
    """Agrega de forma idempotente columnas de seguridad en bases ya desplegadas (Supabase/Postgres y SQLite)."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    dialect = engine.dialect.name

    upgrades: list[tuple[str, str, str, str]] = [
        ("usuarios", "token_version", "INTEGER NOT NULL DEFAULT 1", "INTEGER NOT NULL DEFAULT 1"),
        ("abonos_cxc", "es_anticipo_inicial", "BOOLEAN NOT NULL DEFAULT FALSE", "BOOLEAN NOT NULL DEFAULT 0"),
        ("pedidos_web", "reserva_expira_en", "TIMESTAMP NULL", "DATETIME NULL"),
    ]

    with engine.begin() as conn:
        for table_name, col_name, pg_def, sqlite_def in upgrades:
            if table_name not in tables:
                continue
            existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
            if col_name in existing_cols:
                continue
            if dialect == "postgresql":
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col_name} {pg_def}"))
            else:
                conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {sqlite_def}"))


def lock_query(query: Query, db: Session) -> Query:
    """Aplica SELECT ... FOR UPDATE en motores que lo soportan (PostgreSQL/MySQL) para evitar race conditions."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name != "sqlite":
        return query.with_for_update()
    return query


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
