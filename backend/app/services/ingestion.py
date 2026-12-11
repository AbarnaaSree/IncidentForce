"""Incident ingestion service for IncidentForce.

Handles fingerprint computation, duplicate detection, idempotency keys,
and incident creation with atomic SQLite + GraphSyncOutbox commits.
"""

from __future__ import annotations

import hashlib
from typing import Any, Optional

from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import (
    Alert,
    GraphSyncOutbox,
    IdempotencyKey,
    Incident,
    IncidentEvent,
    Service,
    TeamIdempotencyKey,
)
from ..schemas import IncidentCreate


# ---------------------------------------------------------------------------
# Fingerprint
# ---------------------------------------------------------------------------

def compute_fingerprint(
    source: str,
    service_identifier: str,
    error_signature: str,
) -> str:
    """Compute a deterministic SHA-256 fingerprint for duplicate detection.

    Normalizes whitespace and case so equivalent inputs produce identical
    fingerprints regardless of formatting differences.
    """
    normalized_source = " ".join(source.split()).lower().strip()
    normalized_service = " ".join(service_identifier.split()).lower().strip()
    normalized_error = " ".join(error_signature.split()).lower().strip()
    combined = f"{normalized_source}|{normalized_service}|{normalized_error}"
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Idempotency key helpers
# ---------------------------------------------------------------------------

def check_idempotency_key(db: Session, key: str, *, team_id: str | None = None) -> Optional[Incident]:
    """Return the incident associated with an idempotency key, if any."""
    scoped_team = team_id or db.info.get("team_id")
    if scoped_team:
        scoped = db.execute(
            select(TeamIdempotencyKey.c.incident_id).where(
                TeamIdempotencyKey.c.team_id == scoped_team,
                TeamIdempotencyKey.c.key == key,
            )
        ).scalar_one_or_none()
        if scoped is not None:
            return db.get(Incident, scoped)

        # Read pre-M9 keys for replay compatibility only when their incident
        # belongs to this team. A key owned by another team is not disclosed.
        legacy = db.execute(select(IdempotencyKey).where(IdempotencyKey.key == key)).scalar_one_or_none()
        if legacy is not None and legacy.incident is not None and legacy.incident.team_id == scoped_team:
            return legacy.incident
        return None

    stmt = select(IdempotencyKey).where(IdempotencyKey.key == key)
    result = db.execute(stmt).scalar_one_or_none()
    if result is None or result.incident is None:
        return None
    return result.incident


def record_idempotency_key(db: Session, key: str, incident_id: str, *, team_id: str | None = None) -> None:
    """Record an idempotency key associated with an incident."""
    scoped_team = team_id or db.info.get("team_id")
    if scoped_team:
        db.execute(insert(TeamIdempotencyKey).values(team_id=scoped_team, key=key, incident_id=incident_id))
        return
    db.add(IdempotencyKey(key=key, incident_id=incident_id))


# ---------------------------------------------------------------------------
# Duplicate detection
# ---------------------------------------------------------------------------

def detect_duplicate_by_fingerprint(db: Session, fingerprint: str, *, team_id: str | None = None) -> Optional[Incident]:
    """Return an existing incident with the given fingerprint, if any."""
    stmt = select(Incident).where(Incident.fingerprint == fingerprint)
    scoped_team = team_id or db.info.get("team_id")
    if scoped_team:
        stmt = stmt.where(Incident.team_id == scoped_team)
    return db.execute(stmt).scalar_one_or_none()


# ---------------------------------------------------------------------------
# Event logging
# ---------------------------------------------------------------------------

def log_incident_event(
    db: Session,
    incident_id: str,
    event_type: str,
    actor: str = "system",
    payload: Optional[dict[str, Any]] = None,
) -> IncidentEvent:
    """Append an IncidentEvent (append-only audit history)."""
    event = IncidentEvent(
        incident_id=incident_id,
        event_type=event_type,
        actor=actor,
        payload=payload,
    )
    db.add(event)
    db.flush()
    return event


# ---------------------------------------------------------------------------
# Incident creation
# ---------------------------------------------------------------------------

def create_incident(
    db: Session,
    incident_data: Any,
    actor: str = "system",
    *,
    fingerprint_override: Optional[str] = None,
    team_id_override: Optional[str] = None,
) -> dict[str, Any]:
    """Create an incident with duplicate detection and graph sync outbox.

    Flow:
    1. Check client idempotency key (if provided).
    2. Compute fingerprint.
    3. Check for existing incident with same fingerprint.
    4. Create Incident, link Service, create initial event.
    5. Create GraphSyncOutbox records for Relate synchronization.
    6. Commit Incident + outbox in the same SQLite transaction.
    7. Trigger graph synchronization through the serialized writer.
    8. Return incident data with sync status.

    Returns a dict with keys:
        incident (Incident ORM object)
        graph_sync_status (str): "synced", "pending", or "failed"
        is_duplicate (bool)
    """
    is_duplicate = False
    scoped_team_id = team_id_override or db.info.get("team_id")

    # 1. Check idempotency key
    if incident_data.idempotency_key:
        existing = check_idempotency_key(db, incident_data.idempotency_key, team_id=scoped_team_id)
        if existing is not None:
            return {
                "incident": existing,
                "graph_sync_status": "synced",
                "is_duplicate": True,
                "reason": "idempotency_key_reused",
            }

    # 2. Compute fingerprint
    service_identifier = incident_data.service_id or "unknown"

    fingerprint = fingerprint_override or compute_fingerprint(
        source=incident_data.source,
        service_identifier=service_identifier,
        error_signature=incident_data.title,
    )

    # 3. Check for duplicate by fingerprint
    existing = detect_duplicate_by_fingerprint(db, fingerprint, team_id=scoped_team_id)
    if existing is not None:
        # Record idempotency key if provided and not already recorded
        if incident_data.idempotency_key:
            try:
                record_idempotency_key(db, incident_data.idempotency_key, existing.id, team_id=scoped_team_id)
                db.commit()
            except IntegrityError:
                db.rollback()
        return {
            "incident": existing,
            "graph_sync_status": "synced",
            "is_duplicate": True,
            "reason": "fingerprint_duplicate",
        }

    # 4. Resolve service
    service = None
    if incident_data.service_id:
        stmt = select(Service).where(Service.id == incident_data.service_id)
        service = db.execute(stmt).scalar_one_or_none()

    # 5. Create incident
    incident = Incident(
        fingerprint=fingerprint,
        title=incident_data.title,
        description=incident_data.description,
        source=incident_data.source,
        service_id=service.id if service else None,
        severity=incident_data.severity,
        priority=incident_data.priority,
        status="detected",
        team_id=scoped_team_id,
    )
    db.add(incident)
    db.flush()  # Get incident.id without committing

    # 6. Record idempotency key
    if incident_data.idempotency_key:
        record_idempotency_key(db, incident_data.idempotency_key, str(incident.id), team_id=scoped_team_id)

    # 7. Create initial event
    log_incident_event(
        db,
        str(incident.id),
        "incident_created",
        actor=actor,
        payload={
            "fingerprint": fingerprint,
            "severity": incident_data.severity,
            "priority": incident_data.priority,
            "service_id": incident_data.service_id,
        },
    )

    # 8. Create GraphSyncOutbox records (same SQLite transaction)
    # Create Incident node in Relate first so the AFFECTS edge can resolve it.
    db.add(
        GraphSyncOutbox(
            incident_id=str(incident.id),
            operation="create_node",
            target_table="Incident",
            target_id=str(incident.id),
            payload={
                "label": "Incident",
                "properties": {
                    "id": str(incident.id),
                    "title": incident.title,
                    "description": incident.description,
                    "severity": incident.severity,
                    "priority": incident.priority,
                    "status": incident.status,
                    "source": incident.source,
                    "fingerprint": incident.fingerprint,
                    "detected_at": str(incident.detected_at),
                },
            },
        )
    )

    # Create Service node in Relate (if service exists)
    if service:
        db.add(
            GraphSyncOutbox(
                incident_id=str(incident.id),
                operation="create_node",
                target_table="Service",
                target_id=service.id,
                payload={
                    "label": "Service",
                    "properties": {
                        "id": service.id,
                        "name": service.name,
                        "criticality": service.criticality,
                        "status": service.status,
                    },
                },
            )
        )
        # Create AFFECTS edge: Incident -> Service (both nodes now exist)
        db.add(
            GraphSyncOutbox(
                incident_id=str(incident.id),
                operation="create_edge",
                target_table="AFFECTS",
                target_id=f"{incident.id}->{service.id}",
                payload={
                    "edge_type": "AFFECTS",
                    "source_label": "Incident",
                    "source_key": "id",
                    "source_value": str(incident.id),
                    "target_label": "Service",
                    "target_key": "id",
                    "target_value": service.id,
                    "properties": {"impact_level": "high", "recorded_at": str(incident.detected_at)},
                },
            )
        )

    # 9. Commit Incident + outbox atomically
    from .governance import audit_action, notify_team
    audit_action(db, team_id=incident.team_id, actor_id=db.info.get("actor_id"), action="incident.created", resource_type="incident", resource_id=str(incident.id))
    notify_team(db, team_id=incident.team_id, kind="incident_created", title="New incident", body=incident.title, resource_type="incident", resource_id=str(incident.id), dedupe_key=f"incident:{incident.id}:created")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Re-check for duplicate (concurrent submission may have won)
        # A same-team concurrent submission can be replayed. If the globally
        # scoped legacy key or fingerprint belongs elsewhere, return a safe
        # conflict at the API boundary instead of exposing that record.
        existing = check_idempotency_key(db, incident_data.idempotency_key, team_id=scoped_team_id) if incident_data.idempotency_key else None
        if existing is None:
            existing = detect_duplicate_by_fingerprint(db, fingerprint, team_id=scoped_team_id)
        if existing is not None:
            if incident_data.idempotency_key:
                try:
                    record_idempotency_key(db, incident_data.idempotency_key, existing.id, team_id=scoped_team_id)
                    db.commit()
                except IntegrityError:
                    db.rollback()
            return {
                "incident": existing,
                "graph_sync_status": "pending",
                "is_duplicate": True,
                "reason": "concurrent_duplicate",
            }
        raise

    # Graph synchronization is deferred to the dedicated graph-writer thread.
    # The API endpoint submits the sync work via submit_graph_work(); this
    # service layer only owns SQLite + GraphSyncOutbox. Relate is never
    # touched directly from the API thread (which runs in Starlette's thread
    # pool and would hit Relate's WrongThread guard).
    graph_sync_status = "pending"

    return {
        "incident": incident,
        "graph_sync_status": graph_sync_status,
        "is_duplicate": False,
    }
