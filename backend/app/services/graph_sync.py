"""Graph synchronization service for IncidentForce.

Handles SQLite-to-Relate outbox processing using the M1 single-writer
architecture, now backed by a dedicated graph-writer thread.

All graph writes go through the serialized writer thread, which owns the
single Relate connection. API threads submit work via
``backend.app.graph.manager.submit_graph_work`` and block on the returned
Future, so Relate is never accessed from a Starlette thread-pool thread
(which would raise WrongThread).

Thread-safety: the worker functions receive the SQLAlchemy engine (via
``db.bind``) and create their own session on the writer thread. The API
request's session is never used across threads, avoiding SQLAlchemy
thread-safety issues and deadlocks.

The SQLite transaction and GraphSyncOutbox design are preserved: the API
thread commits the incident and pending outbox records, then the writer
thread performs the Relate writes and updates the outbox statuses using its
own session bound to the same engine.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from ..graph.manager import (
    get_graph_writer_lock,
    get_relate_client,
    is_relate_ready,
    submit_graph_work,
)
from ..graph.relate_repository import RelateRepository
from ..models import GraphSyncOutbox, Incident, Service

MAX_RETRIES = 3


def _make_session(engine: Engine) -> Session:
    """Create a new SQLAlchemy session bound to the given engine.

    Used by worker functions running on the writer thread so they never use
    the API request's session across threads.
    """
    from sqlalchemy.orm import Session as _Session

    return _Session(engine)


# ---------------------------------------------------------------------------
# Work functions executed on the writer thread
# ---------------------------------------------------------------------------

def _apply_outbox_event(repo: RelateRepository, outbox: GraphSyncOutbox) -> None:
    """Apply a single GraphSyncOutbox event through the Relate repository.

    Runs on the writer thread. Uses idempotent MERGE-style operations so
    repeated processing is safe.
    """
    operation = outbox.operation
    payload = outbox.payload or {}

    if operation == "create_node":
        label = payload.get("label", outbox.target_table)
        properties = payload.get("properties", {})
        id_property = properties.get("id") or properties.get("fingerprint") or outbox.target_id
        if label == "Incident":
            repo.merge_node("Incident", "fingerprint", properties)
        else:
            repo.merge_node(label, "id", {**properties, "id": id_property})

    elif operation == "create_edge":
        repo.create_edge(
            source_label=payload.get("source_label", "Incident"),
            source_key=payload.get("source_key", "id"),
            source_value=payload.get("source_value", outbox.incident_id),
            edge_type=payload.get("edge_type", "AFFECTS"),
            target_label=payload.get("target_label", "Service"),
            target_key=payload.get("target_key", "id"),
            target_value=payload.get("target_value", outbox.target_id),
            properties=payload.get("properties", {}),
        )

    elif operation == "create_alert":
        properties = payload.get("properties", {})
        repo.merge_node("Alert", "id", properties)
        repo.create_edge(
            source_label="Incident",
            source_key="id",
            source_value=outbox.incident_id,
            edge_type="TRIGGERED_BY",
            target_label="Alert",
            target_key="id",
            target_value=properties.get("id", outbox.target_id),
        )

    else:
        raise ValueError(f"Unknown graph sync operation: {operation}")


def _process_pending_work(engine: Engine) -> dict[str, int]:
    """Process all pending GraphSyncOutbox events through the graph writer.

    Runs on the writer thread. Uses its own session bound to ``engine``.
    Returns counts: {synced, failed, pending}.
    """
    if not is_relate_ready():
        db = _make_session(engine)
        try:
            stmt = select(GraphSyncOutbox).where(GraphSyncOutbox.status == "pending")
            pending_count = len(db.execute(stmt).scalars().all())
        finally:
            db.close()
        return {"synced": 0, "failed": 0, "pending": pending_count}

    db = _make_session(engine)
    try:
        stmt = (
            select(GraphSyncOutbox)
            .where(GraphSyncOutbox.status == "pending")
            .order_by(GraphSyncOutbox.created_at)
        )
        pending = db.execute(stmt).scalars().all()

        synced = 0
        failed = 0
        still_pending = 0

        relate_client = get_relate_client()
        repo = RelateRepository(relate_client)
        lock = get_graph_writer_lock()

        with lock:
            for outbox in pending:
                try:
                    _apply_outbox_event(repo, outbox)
                    outbox.status = "synced"
                    outbox.synced_at = datetime.now(timezone.utc)
                    outbox.last_error = None
                    db.commit()
                    synced += 1
                except Exception as exc:  # noqa: BLE001
                    outbox.retry_count += 1
                    outbox.last_error = str(exc)
                    msg = str(exc).lower()
                    is_retryable = any(
                        token in msg for token in ("conflict", "locked", "storage locked")
                    )
                    if is_retryable and outbox.retry_count < MAX_RETRIES:
                        outbox.status = "failed"  # will be retried later
                        failed += 1
                    else:
                        outbox.status = "failed"
                        failed += 1
                    db.commit()
                    still_pending += 1

        return {"synced": synced, "failed": failed, "pending": still_pending}
    finally:
        db.close()


def _sync_incident_work(engine: Engine, incident_id: str) -> str:
    """Synchronize a specific incident to Relate.

    Runs on the writer thread. Uses its own session bound to ``engine``.
    Creates/updates Incident node, Service node, and AFFECTS edge using
    idempotent MERGE-style operations, then marks the incident's outbox
    items synced.

    Returns "synced", "pending", or "failed".
    """
    if not is_relate_ready():
        return "pending"

    db = _make_session(engine)
    try:
        stmt = select(Incident).where(Incident.id == incident_id)
        incident = db.execute(stmt).scalar_one_or_none()
        if incident is None:
            return "failed"

        relate_client = get_relate_client()
        repo = RelateRepository(relate_client)
        lock = get_graph_writer_lock()

        with lock:
            try:
                # Create/merge Incident node
                repo.merge_node(
                    "Incident",
                    "fingerprint",
                    {
                        "fingerprint": incident.fingerprint,
                        "id": str(incident.id),
                        "title": incident.title,
                        "description": incident.description or "",
                        "severity": incident.severity,
                        "priority": incident.priority,
                        "status": incident.status,
                        "source": incident.source,
                        "detected_at": str(incident.detected_at),
                    },
                )

                # Create/merge Service node and AFFECTS edge
                if incident.service:
                    repo.merge_node(
                        "Service",
                        "id",
                        {
                            "id": incident.service.id,
                            "name": incident.service.name,
                            "description": incident.service.description or "",
                            "owner_team": incident.service.owner_team or "",
                            "criticality": incident.service.criticality,
                            "status": incident.service.status,
                        },
                    )
                    repo.create_edge(
                        source_label="Incident",
                        source_key="id",
                        source_value=str(incident.id),
                        edge_type="AFFECTS",
                        target_label="Service",
                        target_key="id",
                        target_value=incident.service.id,
                        properties={"impact_level": "high", "recorded_at": str(incident.detected_at)},
                    )

                # Sync alerts
                for alert in incident.alerts:
                    repo.merge_node(
                        "Alert",
                        "id",
                        {
                            "id": str(alert.id),
                            "source": alert.source,
                            "metric": alert.metric,
                            "threshold": alert.threshold,
                            "value": alert.value,
                            "severity": alert.severity,
                            "triggered_at": str(alert.triggered_at),
                        },
                    )
                    repo.create_edge(
                        source_label="Incident",
                        source_key="id",
                        source_value=str(incident.id),
                        edge_type="TRIGGERED_BY",
                        target_label="Alert",
                        target_key="id",
                        target_value=str(alert.id),
                    )

                # Mark outbox items synced
                outbox_stmt = select(GraphSyncOutbox).where(
                    GraphSyncOutbox.incident_id == incident_id,
                    GraphSyncOutbox.status == "pending",
                )
                pending = db.execute(outbox_stmt).scalars().all()
                for o in pending:
                    o.status = "synced"
                    o.synced_at = datetime.now(timezone.utc)
                    o.last_error = None
                db.commit()

                return "synced"
            except Exception:  # noqa: BLE001
                return "failed"
    finally:
        db.close()


def _retry_failed_work(engine: Engine) -> dict[str, int]:
    """Retry failed GraphSyncOutbox events eligible for retry.

    Runs on the writer thread. Uses its own session bound to ``engine``.
    Returns counts: {retried, still_failed}.
    """
    if not is_relate_ready():
        db = _make_session(engine)
        try:
            stmt = select(GraphSyncOutbox).where(GraphSyncOutbox.status == "failed")
            failed_count = len(db.execute(stmt).scalars().all())
        finally:
            db.close()
        return {"retried": 0, "still_failed": failed_count}

    db = _make_session(engine)
    try:
        stmt = (
            select(GraphSyncOutbox)
            .where(GraphSyncOutbox.status == "failed")
            .where(GraphSyncOutbox.retry_count < MAX_RETRIES)
            .order_by(GraphSyncOutbox.created_at)
        )
        retryable = db.execute(stmt).scalars().all()

        retried = 0
        still_failed = 0

        relate_client = get_relate_client()
        repo = RelateRepository(relate_client)
        lock = get_graph_writer_lock()

        with lock:
            for outbox in retryable:
                try:
                    _apply_outbox_event(repo, outbox)
                    outbox.status = "synced"
                    outbox.synced_at = datetime.now(timezone.utc)
                    outbox.last_error = None
                    outbox.retry_count = 0
                    db.commit()
                    retried += 1
                except Exception as exc:  # noqa: BLE001
                    outbox.retry_count += 1
                    outbox.last_error = str(exc)
                    if outbox.retry_count >= MAX_RETRIES:
                        still_failed += 1
                    else:
                        still_failed += 1
                    db.commit()

        return {"retried": retried, "still_failed": still_failed}
    finally:
        db.close()


def _recover_pending_work(engine: Engine) -> dict[str, int]:
    """Recover pending and retryable failed graph sync events on startup.

    Runs on the writer thread. Uses its own session bound to ``engine``.
    """
    if not is_relate_ready():
        db = _make_session(engine)
        try:
            stmt = select(GraphSyncOutbox).where(
                (GraphSyncOutbox.status == "pending")
                | ((GraphSyncOutbox.status == "failed") & (GraphSyncOutbox.retry_count < MAX_RETRIES))
            )
            pending_count = len(db.execute(stmt).scalars().all())
        finally:
            db.close()
        return {"recovered": 0, "degraded": pending_count}

    return _process_pending_work(engine)


# ---------------------------------------------------------------------------
# Public API: submit work to the writer thread and block for the result
# ---------------------------------------------------------------------------


def process_pending_sync(db: Session) -> dict[str, int]:
    """Process all pending GraphSyncOutbox events through the graph writer.

    Submits the work to the writer thread (which owns Relate) and blocks until
    complete. Uses its own session on the writer thread bound to the same
    engine as ``db``. Returns counts: {synced, failed, pending}.
    """
    engine = db.bind
    future = submit_graph_work(lambda: _process_pending_work(engine))
    return future.result()


def sync_incident_to_relate(db: Session, incident_id: str) -> str:
    """Synchronize a specific incident to Relate.

    Submits the work to the writer thread and blocks until complete. Creates
    or updates Incident, Service, and AFFECTS edges in Relate using idempotent
    MERGE-style operations. Uses its own session on the writer thread bound
    to the same engine as ``db``.

    Returns "synced", "pending", or "failed".
    """
    engine = db.bind
    future = submit_graph_work(lambda: _sync_incident_work(engine, incident_id))
    return future.result()


def retry_failed_sync(db: Session) -> dict[str, int]:
    """Retry failed GraphSyncOutbox events eligible for retry.

    Submits the work to the writer thread and blocks until complete.
    Returns counts: {retried, still_failed}.
    """
    engine = db.bind
    future = submit_graph_work(lambda: _retry_failed_work(engine))
    return future.result()


def recover_pending_on_startup(db: Session) -> dict[str, int]:
    """Recover pending and retryable failed graph sync events on startup.

    Submits the work to the writer thread and blocks until complete.
    """
    engine = db.bind
    future = submit_graph_work(lambda: _recover_pending_work(engine))
    return future.result()
