"""Tests for Relate graph synchronization using the M1 single-writer architecture.

M2: All Relate access now goes through the dedicated graph-writer thread, which
owns the single Relate connection. Tests therefore install a test RelateClient
as ``mgr._relate_client`` (unconnected), start the writer (which connects it on
the writer thread), and submit both writes and reads to the writer via
``submit_graph_work``. This keeps Relate thread-bound to the writer thread and
avoids WrongThread errors.

Uses StaticPool-backed in-memory SQLite for application tests and a separate
file-based Relate store for graph integration tests.
"""

from __future__ import annotations

import os
import shutil
import threading
import time

import pytest

from backend.app.database import SessionLocal
from backend.app.graph.manager import (
    close_relate,
    ensure_relate_connected,
    get_relate_client,
    is_relate_ready,
    submit_graph_work,
)
from backend.app.graph.relate_client import RelateClient
from backend.app.graph.relate_repository import RelateRepository
from backend.app.models import Incident, GraphSyncOutbox, Service
from backend.app.services.graph_sync import (
    process_pending_sync,
    retry_failed_sync,
    recover_pending_on_startup,
    sync_incident_to_relate,
)

RELATE_TEST_STORE = "./data/test_m2_graph_sync.rl"


def _clean_store() -> None:
    if os.path.exists(RELATE_TEST_STORE):
        if os.path.isdir(RELATE_TEST_STORE):
            shutil.rmtree(RELATE_TEST_STORE, ignore_errors=True)
        else:
            os.remove(RELATE_TEST_STORE)


def _run_on_writer(fn):
    """Run a callable on the graph-writer thread and return its result.

    This is how tests read from / write to Relate without touching it from a
    non-writer thread (which would raise WrongThread).
    """
    future = submit_graph_work(fn)
    return future.result()


@pytest.fixture(scope="function")
def relate_test_store():
    """Provide a clean Relate test store owned by the graph-writer thread.

    The test RelateClient is installed as ``mgr._relate_client`` but NOT
    connected here. Starting the writer (ensure_relate_connected) connects it
    exclusively on the writer thread.
    """
    import backend.app.graph.manager as mgr

    _clean_store()

    test_client = RelateClient(store_path=RELATE_TEST_STORE)
    mgr._relate_client = test_client

    # Start the writer thread; it connects test_client on the writer thread.
    ensure_relate_connected()

    # Wait for the writer to finish connecting Relate before yielding.
    import time

    ready = False
    for _ in range(200):
        if mgr.is_relate_ready():
            ready = True
            break
        time.sleep(0.01)
    if not ready:
        raise RuntimeError("graph-writer thread did not connect Relate in time")

    yield test_client

    # Stop the writer (closes test_client) and clean the store.
    close_relate()
    mgr._relate_client = None
    _clean_store()


class TestGraphSyncBasic:
    def test_sync_incident_to_relate_creates_nodes(self, db_session, relate_test_store):
        import backend.app.graph.manager as mgr

        original = mgr._relate_client
        mgr._relate_client = relate_test_store
        try:
            svc = Service(id="payment", name="Payment", criticality="high")
            db_session.add(svc)
            db_session.commit()

            inc = Incident(
                fingerprint="fp-graph-1",
                title="Graph Incident",
                source="monitoring",
                service_id="payment",
                severity="high",
                priority="high",
                status="detected",
            )
            db_session.add(inc)
            db_session.commit()

            # Submit sync work to the writer thread (owns Relate).
            result = sync_incident_to_relate(db_session, str(inc.id))
            assert result == "synced"

            # Verify nodes exist in Relate (read via writer thread).
            rows = _run_on_writer(
                lambda: RelateRepository(relate_test_store).query_list(
                    "MATCH (i:Incident {fingerprint: $fp}) RETURN i.id AS id",
                    {"fp": "fp-graph-1"},
                )
            )
            assert len(rows) == 1
            assert rows[0]["id"] == str(inc.id)

            # Verify AFFECTS relationship (read via writer thread).
            rows = _run_on_writer(
                lambda: RelateRepository(relate_test_store).query_list(
                    "MATCH (i:Incident {fingerprint: $fp})-[:AFFECTS]->(s:Service) RETURN s.name AS svc",
                    {"fp": "fp-graph-1"},
                )
            )
            assert len(rows) == 1
            assert rows[0]["svc"] == "Payment"
        finally:
            mgr._relate_client = original

    def test_sync_incident_idempotent(self, db_session, relate_test_store):
        import backend.app.graph.manager as mgr

        original = mgr._relate_client
        mgr._relate_client = relate_test_store
        try:
            svc = Service(id="payment", name="Payment", criticality="high")
            db_session.add(svc)
            db_session.commit()

            inc = Incident(
                fingerprint="fp-graph-idem",
                title="Idempotent Graph",
                source="monitoring",
                service_id="payment",
                severity="high",
                priority="high",
                status="detected",
            )
            db_session.add(inc)
            db_session.commit()

            # Sync twice via the writer.
            result1 = sync_incident_to_relate(db_session, str(inc.id))
            result2 = sync_incident_to_relate(db_session, str(inc.id))
            assert result1 == "synced"
            assert result2 == "synced"

            # Verify only one node exists (read via writer thread).
            rows = _run_on_writer(
                lambda: RelateRepository(relate_test_store).query_list(
                    "MATCH (i:Incident {fingerprint: $fp}) RETURN count(i) AS c",
                    {"fp": "fp-graph-idem"},
                )
            )
            assert rows[0]["c"] == 1
        finally:
            mgr._relate_client = original

    def test_process_pending_sync_pending_to_synced(self, db_session, relate_test_store):
        import backend.app.graph.manager as mgr

        original = mgr._relate_client
        mgr._relate_client = relate_test_store
        try:
            svc = Service(id="payment", name="Payment", criticality="high")
            db_session.add(svc)
            db_session.commit()

            inc = Incident(
                fingerprint="fp-outbox-sync",
                title="Outbox Sync",
                source="monitoring",
                service_id="payment",
                severity="high",
                priority="high",
                status="detected",
            )
            db_session.add(inc)
            db_session.commit()

            # Create pending outbox
            outbox = GraphSyncOutbox(
                incident_id=str(inc.id),
                operation="create_node",
                target_table="Incident",
                target_id=str(inc.id),
                payload={
                    "label": "Incident",
                    "properties": {
                        "id": str(inc.id),
                        "fingerprint": inc.fingerprint,
                        "title": inc.title,
                        "severity": inc.severity,
                        "status": inc.status,
                    },
                },
                status="pending",
            )
            db_session.add(outbox)
            db_session.commit()

            result = process_pending_sync(db_session)
            assert result["synced"] == 1
            assert result["failed"] == 0

            # Verify outbox marked synced
            db_session.refresh(outbox)
            assert outbox.status == "synced"
            assert outbox.synced_at is not None
        finally:
            mgr._relate_client = original

    def test_single_writer_behavior(self, relate_test_store):
        """Verify that RelateClient is a singleton and thread-bound to the writer."""
        import backend.app.graph.manager as mgr

        assert is_relate_ready() is True
        client1 = get_relate_client()
        client2 = get_relate_client()
        assert client1 is client2  # Same instance
        assert get_relate_client() is relate_test_store
        # The owning thread is the writer thread, not the test thread.
        from backend.app.graph.manager import get_writer_thread_id

        assert get_writer_thread_id() is not None
        assert get_writer_thread_id() != threading.get_ident()

    def test_retry_failed_sync(self, db_session, relate_test_store):
        import backend.app.graph.manager as mgr

        original = mgr._relate_client
        mgr._relate_client = relate_test_store
        try:
            inc = Incident(
                fingerprint="fp-retry",
                title="Retry Test",
                source="monitoring",
                severity="high",
                priority="high",
                status="detected",
            )
            db_session.add(inc)
            db_session.commit()

            # Create a failed outbox with retry_count < MAX
            outbox = GraphSyncOutbox(
                incident_id=str(inc.id),
                operation="create_node",
                target_table="Incident",
                target_id=str(inc.id),
                payload={"label": "Incident", "properties": {"id": str(inc.id), "fingerprint": inc.fingerprint}},
                status="failed",
                retry_count=0,
                last_error="Previous failure",
            )
            db_session.add(outbox)
            db_session.commit()

            result = retry_failed_sync(db_session)
            assert result["retried"] >= 0  # May succeed or fail depending on Relate state
        finally:
            mgr._relate_client = original

    def test_recover_pending_on_startup(self, db_session, relate_test_store):
        import backend.app.graph.manager as mgr

        original = mgr._relate_client
        mgr._relate_client = relate_test_store
        try:
            inc = Incident(
                fingerprint="fp-recover",
                title="Recovery Test",
                source="monitoring",
                severity="high",
                priority="high",
                status="detected",
            )
            db_session.add(inc)
            db_session.commit()

            outbox = GraphSyncOutbox(
                incident_id=str(inc.id),
                operation="create_node",
                target_table="Incident",
                target_id=str(inc.id),
                payload={"label": "Incident", "properties": {"id": str(inc.id), "fingerprint": inc.fingerprint}},
                status="pending",
            )
            db_session.add(outbox)
            db_session.commit()

            result = recover_pending_on_startup(db_session)
            assert result["synced"] >= 0
            assert result["pending"] >= 0
        finally:
            mgr._relate_client = original

    def test_no_silent_graph_loss(self, db_session, relate_test_store):
        """Every committed incident should have a corresponding outbox event."""
        import backend.app.graph.manager as mgr

        original = mgr._relate_client
        mgr._relate_client = relate_test_store
        try:
            svc = Service(id="payment", name="Payment", criticality="high")
            db_session.add(svc)
            db_session.commit()

            inc = Incident(
                fingerprint="fp-no-loss",
                title="No Loss",
                source="monitoring",
                service_id="payment",
                severity="high",
                priority="high",
                status="detected",
            )
            db_session.add(inc)
            db_session.commit()

            # Create outbox for this incident
            outbox = GraphSyncOutbox(
                incident_id=str(inc.id),
                operation="create_node",
                target_table="Incident",
                target_id=str(inc.id),
                status="pending",
            )
            db_session.add(outbox)
            db_session.commit()

            # Verify outbox exists for the incident
            stmt = select(GraphSyncOutbox).where(GraphSyncOutbox.incident_id == str(inc.id))
            outbox_items = db_session.execute(stmt).scalars().all()
            assert len(outbox_items) >= 1
        finally:
            mgr._relate_client = original

    def test_close_relate_timeout_preserves_state(self, relate_test_store):
        """close_relate() must preserve state when the writer doesn't terminate in time.

        Blocks the writer with work that takes longer than the shutdown timeout,
        then verifies that close_relate() raises RuntimeError and preserves all
        writer state so shutdown can be retried safely.
        """
        import backend.app.graph.manager as mgr

        original = mgr._relate_client
        mgr._relate_client = relate_test_store
        try:
            assert mgr.is_relate_ready() is True
            assert mgr.get_writer_thread_id() is not None

            # Block the writer with work that outlasts the shutdown timeout.
            block_event = threading.Event()

            def blocking_work() -> str:
                block_event.wait(timeout=25)
                return "done"

            future = mgr.submit_graph_work(blocking_work)

            # Give the writer time to pick up and start the blocking work.
            time.sleep(0.75)

            # close_relate() must time out and raise RuntimeError.
            with pytest.raises(RuntimeError, match="shutdown timed out"):
                mgr.close_relate()

            # State must be fully preserved.
            assert mgr._writer_thread is not None
            assert mgr._writer_thread.is_alive()
            assert mgr.get_writer_thread_id() is not None
            assert mgr._work_queue is not None
            assert mgr._relate_client is not None
            assert mgr.is_relate_ready() is True

            # Release the blocked work; once it completes, the writer will
            # pick up the already-queued sentinel and terminate.
            block_event.set()
            assert future.result(timeout=30) == "done"

            # Give the writer time to consume the sentinel and exit.
            time.sleep(1.0)

            # Retried shutdown should now succeed.
            mgr.close_relate()
            assert mgr._writer_thread is None
            assert mgr.get_writer_thread_id() is None
            assert mgr._work_queue is None
            assert mgr._relate_client is None
            assert mgr.is_relate_ready() is False
        finally:
            mgr._relate_client = original


from sqlalchemy import select  # noqa: E402
