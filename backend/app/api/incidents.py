"""Incident API routes for IncidentForce.

Endpoints:
- POST   /api/v1/incidents          - Create an incident
- GET    /api/v1/incidents          - List incidents (with pagination/filtering)
- GET    /api/v1/incidents/{id}     - Retrieve one incident
- GET    /api/v1/incidents/{id}/events - Get event history
- PATCH  /api/v1/incidents/{id}/status - Update incident lifecycle status
"""

from __future__ import annotations

from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from .deps import get_db_session
from ..models import (
    Alert,
    GraphSyncOutbox,
    Incident,
    IncidentEvent,
    Service,
)
from ..schemas import (
    ErrorResponse,
    GraphSyncOutboxRead,
    IncidentCreate,
    IncidentEventRead,
    IncidentRead,
    IncidentUpdate,
    ServiceRead,
)
from ..services.graph_sync import sync_incident_to_relate
from ..services.ingestion import create_incident

router = APIRouter(prefix="/incidents", tags=["incidents"])

# ---------------------------------------------------------------------------
# Status transition validation
# ---------------------------------------------------------------------------

VALID_TRANSITIONS = {
    "detected": {"acknowledged", "investigating", "failed"},
    "acknowledged": {"investigating", "failed"},
    "investigating": {"identified", "failed"},
    "identified": {"awaiting_approval", "failed"},
    "awaiting_approval": {"resolving", "investigating"},
    "resolving": {"resolved", "failed"},
    "resolved": set(),
    "failed": {"detected"},
}


def validate_transition(current: str, new: str) -> None:
    """Validate a lifecycle status transition. Raises HTTPException if invalid."""
    allowed = VALID_TRANSITIONS.get(current, set())
    if new not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=ErrorResponse(
                detail=f"Invalid status transition from '{current}' to '{new}'",
                code="invalid_transition",
            ).model_dump(),
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _incident_to_read(
    db: Session,
    incident: Incident,
) -> IncidentRead:
    """Convert an Incident ORM object to IncidentRead schema."""
    # Load related data
    events = (
        db.execute(
            select(IncidentEvent)
            .where(IncidentEvent.incident_id == incident.id)
            .order_by(IncidentEvent.timestamp)
        )
        .scalars()
        .all()
    )
    alerts = (
        db.execute(select(Alert).where(Alert.incident_id == incident.id))
        .scalars()
        .all()
    )
    outbox = (
        db.execute(
            select(GraphSyncOutbox)
            .where(GraphSyncOutbox.incident_id == incident.id)
            .order_by(GraphSyncOutbox.created_at.desc())
        )
        .scalars()
        .all()
    )

    # Determine overall graph sync status
    sync_statuses = [o.status for o in outbox]
    if not sync_statuses:
        graph_sync_status = "pending"
    elif all(s == "synced" for s in sync_statuses):
        graph_sync_status = "synced"
    elif any(s == "failed" for s in sync_statuses):
        graph_sync_status = "failed"
    else:
        graph_sync_status = "pending"

    return IncidentRead(
        id=incident.id,
        fingerprint=incident.fingerprint,
        title=incident.title,
        description=incident.description,
        source=incident.source,
        service_id=incident.service_id,
        severity=incident.severity,
        priority=incident.priority,
        status=incident.status,
        detected_at=incident.detected_at,
        resolved_at=incident.resolved_at,
        created_at=incident.created_at,
        updated_at=incident.updated_at,
    )


def _service_to_read(service: Service) -> ServiceRead:
    return ServiceRead(
        id=service.id,
        name=service.name,
        description=service.description,
        owner_team=service.owner_team,
        criticality=service.criticality,
        status=service.status,
        created_at=service.created_at,
        updated_at=service.updated_at,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post(
    "",
    response_model=IncidentRead,
    responses={409: {"model": ErrorResponse}},
)
def create_incident_endpoint(
    response: Response,
    incident_data: IncidentCreate,
    db: Session = Depends(get_db_session),
) -> Any:
    """Create a new incident with duplicate detection and graph sync."""
    result = create_incident(db, incident_data, actor="api")

    incident = result["incident"]
    is_duplicate = result["is_duplicate"]

    # Submit graph synchronization to the dedicated writer thread (which owns
    # the Relate connection) and block until complete. The writer performs the
    # Relate writes and updates the GraphSyncOutbox statuses; this endpoint
    # never touches Relate directly.
    if result["graph_sync_status"] == "pending":
        sync_incident_to_relate(db, str(incident.id))

    # HTTP semantics: newly created incident -> 201; duplicate -> 200.
    response.status_code = (
        status.HTTP_201_CREATED if not is_duplicate else status.HTTP_200_OK
    )

    # Return the incident (re-fetch to get relationships loaded)
    stmt = select(Incident).where(Incident.id == incident.id)
    incident = db.execute(stmt).scalar_one()

    return _incident_to_read(db, incident)


@router.get("", response_model=List[IncidentRead])
def list_incidents(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    status: Optional[str] = Query(None, description="Filter by incident status"),
    severity: Optional[str] = Query(None, description="Filter by severity"),
    service_id: Optional[str] = Query(None, description="Filter by service ID"),
    db: Session = Depends(get_db_session),
) -> Any:
    """List incidents with pagination and optional filtering."""
    stmt = select(Incident)

    if status:
        stmt = stmt.where(Incident.status == status)
    if severity:
        stmt = stmt.where(Incident.severity == severity)
    if service_id:
        stmt = stmt.where(Incident.service_id == service_id)

    stmt = stmt.order_by(Incident.detected_at.desc()).offset(skip).limit(limit)
    incidents = db.execute(stmt).scalars().all()

    return [_incident_to_read(db, inc) for inc in incidents]


@router.get("/{incident_id}", response_model=IncidentRead)
def get_incident(
    incident_id: str,
    db: Session = Depends(get_db_session),
) -> Any:
    """Retrieve a single incident by ID."""
    stmt = select(Incident).where(Incident.id == incident_id)
    incident = db.execute(stmt).scalar_one_or_none()
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorResponse(
                detail=f"Incident {incident_id} not found",
                code="not_found",
            ).model_dump(),
        )
    return _incident_to_read(db, incident)


@router.get("/{incident_id}/events", response_model=List[IncidentEventRead])
def get_incident_events(
    incident_id: str,
    db: Session = Depends(get_db_session),
) -> Any:
    """Return ordered incident event history."""
    # Verify incident exists
    stmt = select(Incident).where(Incident.id == incident_id)
    incident = db.execute(stmt).scalar_one_or_none()
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorResponse(
                detail=f"Incident {incident_id} not found",
                code="not_found",
            ).model_dump(),
        )

    stmt = (
        select(IncidentEvent)
        .where(IncidentEvent.incident_id == incident_id)
        .order_by(IncidentEvent.timestamp)
    )
    events = db.execute(stmt).scalars().all()
    return [IncidentEventRead.model_validate(e) for e in events]


@router.patch(
    "/{incident_id}/status",
    response_model=IncidentRead,
    responses={409: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def update_incident_status(
    incident_id: str,
    update: IncidentUpdate,
    db: Session = Depends(get_db_session),
) -> Any:
    """Update incident lifecycle status with transition validation."""
    stmt = select(Incident).where(Incident.id == incident_id)
    incident = db.execute(stmt).scalar_one_or_none()
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorResponse(
                detail=f"Incident {incident_id} not found",
                code="not_found",
            ).model_dump(),
        )

    previous_status = incident.status
    new_status = update.status

    validate_transition(previous_status, new_status)

    incident.status = new_status
    from ..services.governance import audit_action, notify_team
    audit_action(db, team_id=incident.team_id, actor_id=db.info.get("actor_id"), action="incident.status_changed", resource_type="incident", resource_id=str(incident.id), metadata={"previous_status": previous_status, "new_status": new_status})
    notify_team(db, team_id=incident.team_id, kind="incident_status_changed", title="Incident status changed", body=f"{incident.title}: {previous_status} → {new_status}", resource_type="incident", resource_id=str(incident.id), dedupe_key=f"incident:{incident.id}:status:{new_status}")
    if new_status == "resolved":
        from datetime import datetime, timezone
        incident.resolved_at = datetime.now(timezone.utc)
    elif previous_status == "resolved" and new_status != "resolved":
        incident.resolved_at = None

    # Log the transition
    from ..services.audit import log_status_changed
    log_status_changed(db, incident, previous_status, new_status, actor="api")

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=ErrorResponse(
                detail="Failed to update incident status due to conflict",
                code="conflict",
            ).model_dump(),
        )

    db.refresh(incident)
    return _incident_to_read(db, incident)
