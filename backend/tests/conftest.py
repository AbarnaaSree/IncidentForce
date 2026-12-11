"""Pytest configuration and fixtures for IncidentForce M2 tests.

Provides isolated in-memory SQLite databases for application tests
and a separate in-memory Relate store for graph integration tests.

Uses StaticPool so the in-memory SQLite database is shared across
all threads (required for FastAPI TestClient which runs in a thread pool).
"""

from __future__ import annotations

import os
import sys
from typing import Generator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Ensure the project root is on the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend.app.api import incidents as incidents_router
from backend.app.api import ai as ai_router
from backend.app.api import websites as websites_router
from backend.app.api.deps import get_db_session
from backend.app.database import Base, get_db
from backend.app.models import Incident, Service
from fastapi.middleware.cors import CORSMiddleware


# ---------------------------------------------------------------------------
# SQLite test database (in-memory, shared across threads via StaticPool)
# ---------------------------------------------------------------------------

def _create_test_engine():
    """Create an in-memory SQLite engine shared across threads.

    StaticPool ensures all connections use the same in-memory database,
    which is required because FastAPI TestClient runs request handlers
    in a thread pool.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    # Enable foreign key enforcement for SQLite
    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


test_engine = _create_test_engine()

TestSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine,
)


def _create_test_app() -> FastAPI:
    """Create a FastAPI app for testing without the Relate lifespan."""
    app = FastAPI(title="IncidentForce Test", version="0.2.0")

    # Configure CORS for frontend integration tests
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["Content-Type", "Authorization"],
    )

    app.include_router(incidents_router.router, prefix="/api/v1")
    app.include_router(ai_router.router, prefix="/api/v1")
    app.include_router(websites_router.router, prefix="/api/v1")

    return app


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """Provide an isolated in-memory SQLite session for direct DB access.

    Creates all tables before the test and drops them after.
    Use this for seeding data and direct database assertions.
    """
    Base.metadata.create_all(bind=test_engine)
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient.

    Each API request gets its own SQLAlchemy session (created within the
    thread pool), but all sessions share the same in-memory database via
    StaticPool. Data seeded via db_session is visible to API requests.
    """
    test_app = _create_test_app()

    async def override_get_db_session():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db_session] = override_get_db_session
    try:
        yield TestClient(test_app)
    finally:
        test_app.dependency_overrides.clear()


# Relate test store (separate from production data)
RELATE_TEST_STORE = "./data/test_m2_relate.rl"


@pytest.fixture(scope="function")
def relate_test_client():
    """Provide a RelateClient connected to a separate in-memory store for graph tests."""
    import relate
    db = relate.connect(":memory:")
    yield db
    db.close()
