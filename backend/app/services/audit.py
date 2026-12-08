"""Audit and event logging service for IncidentForce.

Provides reusable functions for logging incident lifecycle events,
alert associations, and graph synchronization events to IncidentEvent.

All events are append-only. Secrets are never stored in payloads.
"""

from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models import Incident, IncidentEvent
from .ingestion import log_incident_event


def log_incident_created(
    db: Session,
    incident: Incident,
    actor: str = "system",
    fingerprint: Optional[str] = None,
) -> IncidentEvent:
    """Log incident creation event."""
    return log_incident_event(
        db,
        str(incident.id),
        "incident_created",
        actor=actor,
        payload={
            "fingerprint": fingerprint or incident.fingerprint,
            "title": incident.title,
            "severity": incident.severity,
            "priority": incident.priority,
            "service_id": incident.service_id,
        },
    )


def log_status_changed(
    db: Session,
    incident: Incident,
    previous_status: str,
    new_status: str,
    actor: str = "system",
) -> IncidentEvent:
    """Log incident status change event."""
    return log_incident_event(
        db,
        str(incident.id),
        "status_changed",
        actor=actor,
        payload={
            "previous_status": previous_status,
            "new_status": new_status,
            "incident_id": str(incident.id),
        },
    )


def log_alert_linked(
    db: Session,
    incident: Incident,
    alert_id: str,
    actor: str = "system",
) -> IncidentEvent:
    """Log alert-to-incident association event."""
    return log_incident_event(
        db,
        str(incident.id),
        "alert_linked",
        actor=actor,
        payload={
            "alert_id": alert_id,
            "incident_id": str(incident.id),
        },
    )


def log_graph_sync_pending(
    db: Session,
    incident: Incident,
    operation: str,
    actor: str = "system",
) -> IncidentEvent:
    """Log that a graph sync event is pending."""
    return log_incident_event(
        db,
        str(incident.id),
        "graph_sync_pending",
        actor=actor,
        payload={
            "operation": operation,
            "incident_id": str(incident.id),
        },
    )


def log_graph_sync_completed(
    db: Session,
    incident: Incident,
    operation: str,
    actor: str = "system",
) -> IncidentEvent:
    """Log that a graph sync event completed successfully."""
    return log_incident_event(
        db,
        str(incident.id),
        "graph_sync_completed",
        actor=actor,
        payload={
            "operation": operation,
            "incident_id": str(incident.id),
        },
    )


def log_graph_sync_failed(
    db: Session,
    incident: Incident,
    operation: str,
    error: str,
    actor: str = "system",
) -> IncidentEvent:
    """Log that a graph sync event failed."""
    return log_incident_event(
        db,
        str(incident.id),
        "graph_sync_failed",
        actor=actor,
        payload={
            "operation": operation,
            "incident_id": str(incident.id),
            "error": error,
        },
    )
