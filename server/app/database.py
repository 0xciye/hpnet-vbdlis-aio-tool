from __future__ import annotations

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "postgresql+psycopg://hpnet:hpnet@db/hpnet")


def build_engine(url: str | None = None):
    selected = url or database_url()
    return create_engine(selected, pool_pre_ping=True,
                         connect_args={"check_same_thread": False} if selected.startswith("sqlite") else {})


engine = build_engine()
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def session_dependency():
    with SessionLocal() as session:
        yield session
