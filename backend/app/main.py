"""IncidentForce FastAPI application.

M2: SQLite Application Layer & Incident Ingestion.
M3: Agent Session Management.

Endpoints:
- GET     /health
- POST    /api/v1/incidents
- GET     /api/v1/incidents
- GET     /api/v1/incidents/{incident_id}
- GET     /api/v1/incidents/{incident_id}/events
- PATCH   /api/v1/incidents/{incident_id}/status
- POST    /api/v1/sessions
- GET     /api/v1/sessions
- GET     /api/v1/sessions/{session_id}
- POST    /api/v1/sessions/{session_id}/start
- POST    /api/v1/sessions/{session_id}/pause
- POST    /api/v1/sessions/{session_id}/resume
- POST    /api/v1/sessions/{session_id}/stop
- POST    /api/v1/sessions/{session_id}/complete
- POST    /api/v1/sessions/{session_id}/fail
- GET     /api/v1/sessions/{session_id}/logs
- GET     /api/v1/sessions/{session_id}/report
- POST    /api/v1/websites
- GET     /api/v1/websites
- GET     /api/v1/websites/{website_id}
- PATCH   /api/v1/websites/{website_id}
- DELETE  /api/v1/websites/{website_id}
- POST    /api/v1/websites/{website_id}/check
- GET     /api/v1/websites/{website_id}/checks
- GET     /api/v1/websites/{website_id}/status

M5: Website Monitoring Agent. Uses the existing M2 GraphSyncOutbox and
dedicated graph-writer thread for all Relate synchronization.

Relate graph memory is managed by the M1 RelateClient singleton,
accessed through backend/app/graph/manager.py.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from .api import capabilities as capabilities_router
from .api import ai as ai_router
from .api import incidents as incidents_router
from .api import sessions as sessions_router
from .api import websites as websites_router
from .database import create_db_and_tables, engine, SessionLocal
from .graph.manager import close_relate, ensure_relate_connected, is_relate_ready
from .models import Incident, Service
from . import models  # noqa: F401 ensure all models registered (Website, WebsiteCheck registered here)
from .services.graph_sync import recover_pending_on_startup
from .services.website_monitor_scheduler import scheduler as monitor_scheduler
from .api.auth import router as auth_router, current_user, require_operational_write
from .api.governance import router as governance_router
from .migrations import upgrade_database


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

SEED_SERVICES = [
    {
        "id": "database",
        "name": "Database Service",
        "description": "Primary relational database for the e-commerce platform",
        "owner_team": "platform-data",
        "criticality": "high",
        "status": "active",
    },
    {
        "id": "payment",
        "name": "Payment Service",
        "description": "Payment processing service",
        "owner_team": "payments",
        "criticality": "high",
        "status": "active",
    },
    {
        "id": "orders",
        "name": "Orders Service",
        "description": "Order management service",
        "owner_team": "orders",
        "criticality": "high",
        "status": "active",
    },
]


def _seed_services(db) -> None:
    """Idempotently seed reference services."""
    for svc in SEED_SERVICES:
        existing = db.execute(
            select(Service).where(Service.id == svc["id"])
        ).scalar_one_or_none()
        if existing is None:
            db.add(Service(**svc))
    db.commit()


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    upgrade_database()
    create_db_and_tables()

    # Seed reference services
    db = SessionLocal()
    try:
        _seed_services(db)
    finally:
        db.close()

    # Start the dedicated graph-writer thread, which owns the single Relate
    # connection. Relate is connected on the writer thread, not the event-loop
    # thread, so API route handlers (Starlette thread pool) never touch Relate
    # directly; they submit graph-sync work via submit_graph_work().
    ensure_relate_connected()

    monitor_scheduler.start()

    # Recover pending graph sync events from previous runs (runs on the writer
    # thread via submit_graph_work).
    db = SessionLocal()
    try:
        recover_pending_on_startup(db)
    finally:
        db.close()

    yield

    # Shutdown
    monitor_scheduler.stop()
    close_relate()


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="IncidentForce",
    version="0.2.0",
    description="Graph-powered autonomous AI incident response platform",
    lifespan=lifespan,
)

DEFAULT_CORS_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def _cors_origins_from_env(value: str | None = None) -> list[str]:
    """Return explicit browser origins; wildcard CORS is never permitted."""
    raw = os.getenv("INCIDENTFORCE_CORS_ORIGINS", "") if value is None else value
    origins = list(dict.fromkeys(origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip()))
    if not origins:
        return DEFAULT_CORS_ORIGINS.copy()
    if "*" in origins:
        raise ValueError("INCIDENTFORCE_CORS_ORIGINS must list explicit origins; '*' is not allowed")
    return origins


# Development defaults are replaceable by comma-separated production origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins_from_env(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["Content-Type", "Authorization", "X-IncidentForce-Team"],
)

# All operational APIs now require a valid account; the health endpoint remains public.
_auth_guard = [Depends(current_user)]
_operational_guard = [Depends(current_user), Depends(require_operational_write)]
app.include_router(incidents_router.router, prefix="/api/v1", dependencies=_operational_guard)
app.include_router(sessions_router.router, prefix="/api/v1", dependencies=_operational_guard)
app.include_router(capabilities_router.router, prefix="/api/v1")
app.include_router(ai_router.router, prefix="/api/v1", dependencies=_auth_guard)
app.include_router(websites_router.router, prefix="/api/v1", dependencies=_operational_guard)
app.include_router(auth_router)
app.include_router(governance_router)


@app.get("/health", tags=["health"])
async def health() -> dict:
    """Health endpoint with Relate sync status."""
    relate_available = is_relate_ready()
    return {
        "status": "healthy",
        "version": "0.2.0",
        "relate_sync": "available" if relate_available else "degraded",
        "database": "sqlite",
    }
