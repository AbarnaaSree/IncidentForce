"""Bounded, read-only incident context for the advisory AI assistant."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..models import (
    AgentSession,
    AgentSessionLog,
    Alert,
    Incident,
    IncidentEvent,
    Service,
    Website,
    WebsiteCheck,
)


EVENT_LIMIT = 20
ALERT_LIMIT = 20
SESSION_LIMIT = 6
SESSION_LOG_LIMIT = 36
WEBSITE_LIMIT = 3
WEBSITE_CHECK_LIMIT = 3


def _clip(value: Any, limit: int = 500) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, str):
        return value[:limit]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    encoded = json.dumps(value, ensure_ascii=False, default=str)
    if len(encoded) <= limit:
        return json.loads(encoded)
    return {"truncated": True, "preview": encoded[:limit]}


def _row_dict(row: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    return {field: _clip(getattr(row, field)) for field in fields}


def build_incident_context(db: Session, incident_id: str) -> dict[str, Any] | None:
    """Fetch one incident and bounded, explicitly related operational records.

    The function performs SELECTs only. Website records are attached only when
    an incident event contains the exact ``website_id`` emitted by M5.
    """
    incident = db.execute(
        select(Incident).where(Incident.id == incident_id)
    ).scalar_one_or_none()
    if incident is None:
        return None

    service = None
    if incident.service_id:
        service = db.execute(
            select(Service).where(Service.id == incident.service_id)
        ).scalar_one_or_none()

    events = list(
        db.execute(
            select(IncidentEvent)
            .where(IncidentEvent.incident_id == incident_id)
            .order_by(desc(IncidentEvent.timestamp), desc(IncidentEvent.id))
            .limit(EVENT_LIMIT)
        ).scalars()
    )[::-1]
    alerts = list(
        db.execute(
            select(Alert)
            .where(Alert.incident_id == incident_id)
            .order_by(desc(Alert.triggered_at), desc(Alert.id))
            .limit(ALERT_LIMIT)
        ).scalars()
    )
    sessions = list(
        db.execute(
            select(AgentSession)
            .where(AgentSession.incident_id == incident_id)
            .order_by(desc(AgentSession.created_at), desc(AgentSession.id))
            .limit(SESSION_LIMIT)
        ).scalars()
    )

    session_ids = [session.id for session in sessions]
    logs_by_session: dict[str, list[AgentSessionLog]] = {
        session_id: [] for session_id in session_ids
    }
    log_counts: dict[str, int] = {}
    if session_ids:
        log_counts = dict(db.execute(
            select(AgentSessionLog.session_id, func.count(AgentSessionLog.id))
            .where(AgentSessionLog.session_id.in_(session_ids))
            .group_by(AgentSessionLog.session_id)
        ).all())
        logs = list(
            db.execute(
                select(AgentSessionLog)
                .where(AgentSessionLog.session_id.in_(session_ids))
                .order_by(desc(AgentSessionLog.timestamp), desc(AgentSessionLog.id))
                .limit(SESSION_LOG_LIMIT)
            ).scalars()
        )[::-1]
        for log in logs:
            logs_by_session.setdefault(log.session_id, []).append(log)

    # M5 records this exact key in website failure/recovery event payloads.
    # No name, URL, title, or substring matching is used to infer a link.
    website_ids = list(dict.fromkeys(
        str(event.payload["website_id"])
        for event in events
        if isinstance(event.payload, dict) and event.payload.get("website_id")
    ))[:WEBSITE_LIMIT]
    websites = []
    for website in db.execute(
        select(Website).where(Website.id.in_(website_ids)).limit(WEBSITE_LIMIT)
    ).scalars() if website_ids else []:
        checks = list(
            db.execute(
                select(WebsiteCheck)
                .where(WebsiteCheck.website_id == website.id)
                .order_by(desc(WebsiteCheck.checked_at), desc(WebsiteCheck.id))
                .limit(WEBSITE_CHECK_LIMIT)
            ).scalars()
        )
        websites.append({
            **_row_dict(website, (
                "id", "name", "url", "description", "enabled", "status",
                "interval_seconds", "timeout_seconds", "last_check_at", "last_success_at",
            )),
            "checks": [
                _row_dict(check, (
                    "id", "checked_at", "status_code", "response_time_ms",
                    "available", "error_category", "error_message",
                ))
                for check in checks
            ],
        })

    session_context = []
    for session in sessions:
        session_logs = logs_by_session.get(session.id, [])
        started_at = session.started_at
        end_at = (
            session.completed_at or session.failed_at or session.stopped_at
            or datetime.now(timezone.utc)
        )
        duration = None
        if started_at is not None:
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=timezone.utc)
            if end_at.tzinfo is None:
                end_at = end_at.replace(tzinfo=timezone.utc)
            duration = (end_at - started_at).total_seconds()
        session_context.append({
            **_row_dict(session, (
                "id", "agent_type", "name", "description", "status", "created_at",
                "started_at", "paused_at", "resumed_at", "stopped_at", "completed_at",
                "failed_at", "input_data", "result_data", "error_message",
            )),
            "report": {
                "status": session.status,
                "log_count": log_counts.get(session.id, 0),
                "total_duration_seconds": duration,
                "included_log_count": len(session_logs),
                "log_history_truncated": log_counts.get(session.id, 0) > len(session_logs),
            },
            "logs": [
                _row_dict(log, ("id", "event_type", "message", "log_metadata", "timestamp"))
                for log in session_logs
            ],
        })

    return {
        "incident": _row_dict(incident, (
            "id", "title", "description", "source", "service_id", "severity",
            "priority", "status", "detected_at", "resolved_at", "created_at", "updated_at",
        )),
        "service": _row_dict(service, (
            "id", "name", "description", "owner_team", "criticality", "status",
        )) if service else None,
        "events": [
            _row_dict(event, ("id", "event_type", "actor", "timestamp", "payload"))
            for event in events
        ],
        "alerts": [
            _row_dict(alert, (
                "id", "source", "metric", "threshold", "value", "severity", "triggered_at",
            ))
            for alert in alerts
        ],
        "sessions": session_context,
        "websites": websites,
        "limits": {
            "events": EVENT_LIMIT,
            "alerts": ALERT_LIMIT,
            "sessions": SESSION_LIMIT,
            "session_logs_total": SESSION_LOG_LIMIT,
            "websites": WEBSITE_LIMIT,
            "website_checks_each": WEBSITE_CHECK_LIMIT,
        },
    }


def incident_context_summary(context: dict[str, Any]) -> str:
    """Describe the records actually included in the provider request."""
    incident = context["incident"]
    service = "with service details" if context["service"] else "without service details"
    event_count = len(context["events"])
    alert_count = len(context["alerts"])
    session_count = len(context["sessions"])
    website_count = len(context["websites"])
    included_logs = sum(len(session["logs"]) for session in context["sessions"])
    total_logs = sum(session["report"]["log_count"] for session in context["sessions"])
    website_checks = sum(len(website["checks"]) for website in context["websites"])
    return (
        f"Incident {incident['id']} ({incident['status']}, {incident['severity']}), {service}; "
        f"{event_count} {'event' if event_count == 1 else 'events'}, "
        f"{alert_count} {'alert' if alert_count == 1 else 'alerts'}, "
        f"{session_count} related sessions; {included_logs} session logs included "
        f"({total_logs} total logs for these sessions); "
        f"{website_count} websites and {website_checks} checks linked by explicit event IDs. "
        "Graph data was not queried; no graph query API is exposed to this application."
    )


def incident_context_ids(context: dict[str, Any]) -> set[str]:
    """Return identifiers that a structured AI finding is permitted to cite."""
    ids: set[str] = set()
    for row in [context["incident"], context["service"], *context["events"], *context["alerts"]]:
        if isinstance(row, dict) and row.get("id"):
            ids.add(str(row["id"]))
    for session in context["sessions"]:
        ids.add(str(session["id"]))
        ids.update(str(log["id"]) for log in session["logs"] if log.get("id"))
    for website in context["websites"]:
        ids.add(str(website["id"]))
        ids.update(str(check["id"]) for check in website["checks"] if check.get("id"))
    return ids
