"""Integration test: real FastAPI lifespan + POST /api/v1/incidents.

Verifies that creating an incident through the actual application endpoint
triggers graph synchronization through the dedicated graph-writer thread
(which owns the single Relate connection), producing the Incident node,
Service node, and AFFECTS edge in Relate — without WrongThread errors.

The writer thread is started by the FastAPI lifespan. API route handlers run
in Starlette's thread pool and submit graph-sync work to the writer via
submit_graph_work, blocking until the writer completes.
"""

from __future__ import annotations

import os
import shutil

import pytest
from fastapi.testclient import TestClient
from types import SimpleNamespace

# Use a dedicated Relate store for this integration test so production data
# under ./data/incidentforce.rl is not touched. Read at writer-start time in
# manager._writer_loop.
os.environ["INCIDENTFORCE_RELATE_STORE"] = "./data/test_m2_api_graph_sync.rl"

from backend.app.database import SessionLocal  # noqa: E402
from backend.app.graph.manager import close_relate, get_relate_client, is_relate_ready, submit_graph_work  # noqa: E402
from backend.app.graph.relate_repository import RelateRepository  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.api.auth import current_user, require_operational_write  # noqa: E402
from backend.app.models import GraphSyncOutbox, Incident  # noqa: E402
from sqlalchemy import delete, select  # noqa: E402

RELATE_TEST_STORE = "./data/test_m2_api_graph_sync.rl"


def _clean_store() -> None:
    if os.path.exists(RELATE_TEST_STORE):
        if os.path.isdir(RELATE_TEST_STORE):
            shutil.rmtree(RELATE_TEST_STORE, ignore_errors=True)
        else:
            os.remove(RELATE_TEST_STORE)


@pytest.fixture(scope="function", autouse=True)
def _isolate():
    _clean_store()
    yield
    close_relate()
    _clean_store()


@pytest.fixture
def graph_sync_test_identity():
    """Keep this M2 transport test focused on graph sync, not M9 auth policy."""
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(id="graph-sync-test-user")
    app.dependency_overrides[require_operational_write] = lambda: None
    yield
    app.dependency_overrides.clear()


def test_api_incident_creation_triggers_graph_sync_via_lifespan(graph_sync_test_identity):
    """POST /api/v1/incidents via real lifespan syncs to Relate without WrongThread."""
    with TestClient(app) as client:
        # The lifespan started the graph-writer thread and connected Relate on it.
        assert is_relate_ready() is True

        # Seed-free: the lifespan already seeded the reference services
        # (database, payment, orders) into SQLite.
        resp = client.post(
            "/api/v1/incidents",
            json={
                "title": "API Integration Incident",
                "description": "Database connection pool exhausted on Payment Service",
                "source": "monitoring",
                "service_id": "payment",
                "severity": "high",
                "priority": "high",
            },
        )
        assert resp.status_code == 201, f"Expected 201, got {resp.status_code}: {resp.text}"
        incident = resp.json()
        incident_id = incident["id"]
        assert incident["status"] == "detected"
        assert incident["service_id"] == "payment"

        # Verify GraphSyncOutbox was marked synced by the writer thread.
        db = SessionLocal()
        try:
            outbox = (
                db.execute(
                    select(GraphSyncOutbox).where(
                        GraphSyncOutbox.incident_id == incident_id
                    ).order_by(GraphSyncOutbox.created_at)
                )
                .scalars()
                .all()
            )
            assert len(outbox) == 3, f"Expected 3 outbox items, got {len(outbox)}"
            statuses = {o.status for o in outbox}
            assert statuses == {"synced"}, statuses
        finally:
            db.close()

        # Verify the Relate graph relationship (read submitted to the writer
        # thread, which owns the Relate connection).
        rows = submit_graph_work(
            lambda: RelateRepository(get_relate_client()).query_list(
                "MATCH (i:Incident {id: $id})-[:AFFECTS]->(s:Service) RETURN s.name AS service",
                {"id": incident_id},
            )
        ).result()
        services = [r["service"] for r in rows]
        assert "Payment Service" in services, services

        # Verify the Incident node exists in Relate (read via writer thread).
        rows = submit_graph_work(
            lambda: RelateRepository(get_relate_client()).query_list(
                "MATCH (i:Incident {id: $id}) RETURN i.id AS id, i.title AS title",
                {"id": incident_id},
            )
        ).result()
        assert len(rows) == 1
        assert rows[0]["id"] == incident_id

        # Clean up the test incident from SQLite (test data only; existing data untouched).
        db = SessionLocal()
        try:
            db.execute(delete(GraphSyncOutbox).where(GraphSyncOutbox.incident_id == incident_id))
            db.execute(delete(Incident).where(Incident.id == incident_id))
            db.commit()
        finally:
            db.close()
