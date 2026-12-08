"""SQLite database configuration for IncidentForce.

Provides SQLAlchemy 2.x engine, session factory, and declarative Base.
Reads SQLITE_DB_PATH from environment variables.
"""

from __future__ import annotations

import os
from typing import AsyncGenerator, Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker, DeclarativeBase

SQLITE_DB_PATH = os.getenv("SQLITE_DB_PATH", "./data/incidentforce.db")

# Ensure the parent directory exists for file-based SQLite
_db_dir = os.path.dirname(SQLITE_DB_PATH)
if _db_dir and not os.path.exists(_db_dir):
    os.makedirs(_db_dir, exist_ok=True)

# SQLite-specific connect args: check_same_thread=False allows the connection
# to be used across FastAPI async endpoints that may run on different threads.
DATABASE_URL = f"sqlite:///{SQLITE_DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


class Base(DeclarativeBase):
    """Shared SQLAlchemy declarative base for all IncidentForce models."""
    pass


def create_db_and_tables() -> None:
    """Create all database tables defined on Base.metadata."""
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Dependency that yields a SQLAlchemy session and closes it after use."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_db_sync() -> Session:
    """Return a new SQLAlchemy session for synchronous use (e.g., graph writer thread)."""
    return SessionLocal()
