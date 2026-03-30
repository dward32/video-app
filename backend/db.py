"""Database engine + session factory (SQLite locally, PostgreSQL on Render)."""

from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models import Base

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        # Render / Heroku sometimes use postgres://
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://") :]
        # SQLAlchemy 2 + psycopg (v3) driver
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url
    data_dir = os.path.join(_BACKEND_DIR, "data")
    os.makedirs(data_dir, exist_ok=True)
    return f"sqlite:///{os.path.join(data_dir, 'gallery.db')}"


def _connect_args(url: str) -> dict:
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    return {}


_db_url = database_url()
_engine = create_engine(_db_url, connect_args=_connect_args(_db_url))
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine)


def init_db() -> None:
    Base.metadata.create_all(bind=_engine)


def get_engine():
    return _engine
