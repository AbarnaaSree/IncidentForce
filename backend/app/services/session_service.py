"""Agent session management service for IncidentForce M3.

Provides a generic, reusable session lifecycle for all IncidentForce agents
(triage, investigation, RCA, resolution, communication). Future agents attach
execution logic to this session management infrastructure.

Responsibilities:
- Create sessions with validation
- Validate lifecycle transitions (centralized state machine)
- Start / pause / resume / stop / complete / fail sessions
- Append-only session logs
- Retrieve session details, logs, and reports

All state changes and their corresponding log entries are committed in the
same SQLAlchemy transaction. A failed transaction rolls back both.

Relate integration: session persistence is SQLite-only for M3. Graph
synchronization (AgentSession node, WORKS_ON edge) is documented as a planned
M3+ extension and will reuse the existing GraphSyncOutbox + dedicated
graph-writer thread architecture when implemented. No second graph connection
or graph-writer thread is created.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    AgentSession,
    AgentSessionLog,
    Incident,
    SESSION_TRANSITIONS,
    TERMINAL_STATUSES,
    VALID_SESSION_STATUSES,
)
from ..schemas import (
    AgentSessionCreate,
    AgentSessionRead,
    AgentSessionReport,
    AgentSessionLogRead,
    AGENT_TYPES,
)


# ---------------------------------------------------------------------------
# Transition helpers
# ---------------------------------------------------------------------------

def _validate_transition(current_status: str, new_status: str) -> None:
    """Validate a session lifecycle transition.

    Raises ValueError if the transition is invalid or the current status is
    terminal.
    """
    if current_status in TERMINAL_STATUSES:
        raise ValueError(
            f"Cannot transition from terminal status '{current_status}' to '{new_status}'"
        )
    allowed = SESSION_TRANSITIONS.get(current_status, set())
    if new_status not in allowed:
        raise ValueError(
            f"Invalid session transition from '{current_status}' to '{new_status}'. "
            f"Allowed: {sorted(allowed)}"
        )


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Log helpers
# ---------------------------------------------------------------------------

def _add_log(
    db: Session,
    session: AgentSession,
    event_type: str,
    message: str,
    log_metadata: Optional[dict[str, Any]] = None,
    actor: str = "system",
) -> AgentSessionLog:
    """Append an AgentSessionLog entry (append-only). Flushes to get the id.

    The actor is stored in log_metadata to avoid a schema migration.
    """
    metadata = dict(log_metadata) if log_metadata else {}
    metadata["actor"] = actor

    log = AgentSessionLog(
        session_id=str(session.id),
        event_type=event_type,
        message=message,
        log_metadata=metadata,
    )
    db.add(log)
    db.flush()
    return log


# ---------------------------------------------------------------------------
# Session service operations
# ---------------------------------------------------------------------------

def create_session(
    db: Session,
    session_data: AgentSessionCreate,
    actor: str = "system",
) -> AgentSessionRead:
    """Create a new agent session with status 'created'.

    Validates the referenced incident exists (if incident_id supplied).
    Validates agent_type is a supported type.
    Records a session_created log entry.
    Returns the created session as AgentSessionRead.
    """
    # Validate agent type
    if session_data.agent_type not in AGENT_TYPES:
        raise ValueError(
            f"Unsupported agent_type '{session_data.agent_type}'. "
            f"Supported types: {', '.join(sorted(AGENT_TYPES))}"
        )

    # Validate incident reference
    if session_data.incident_id:
        incident = db.execute(
            select(Incident).where(Incident.id == session_data.incident_id)
        ).scalar_one_or_none()
        if incident is None:
            raise ValueError(f"Incident {session_data.incident_id} not found")

    # Create session
    session = AgentSession(
        agent_type=session_data.agent_type,
        name=session_data.name,
        description=session_data.description,
        incident_id=session_data.incident_id,
        input_data=session_data.input_data,
        status="created",
    )
    db.add(session)
    db.flush()  # Get session.id without committing

    from .governance import audit_action
    audit_action(db, team_id=session.team_id, actor_id=db.info.get("actor_id"), action="session.created", resource_type="session", resource_id=session.id)

    # Append-only log
    _add_log(
        db,
        session,
        "session_created",
        f"Session '{session.name}' created for agent type '{session.agent_type}'",
        log_metadata={
            "agent_type": session.agent_type,
            "name": session.name,
            "incident_id": session.incident_id,
        },
        actor=actor,
    )

    db.commit()
    db.refresh(session)

    return AgentSessionRead.model_validate(session)


def get_session(db: Session, session_id: str) -> Optional[AgentSessionRead]:
    """Retrieve a session by ID. Returns None if not found."""
    session = db.execute(
        select(AgentSession).where(AgentSession.id == session_id)
    ).scalar_one_or_none()
    if session is None:
        return None
    return AgentSessionRead.model_validate(session)


def list_sessions(
    db: Session,
    skip: int = 0,
    limit: int = 50,
    status: Optional[str] = None,
    agent_type: Optional[str] = None,
    incident_id: Optional[str] = None,
) -> list[AgentSessionRead]:
    """List sessions with optional filtering and pagination."""
    stmt = select(AgentSession)

    if status:
        stmt = stmt.where(AgentSession.status == status)
    if agent_type:
        stmt = stmt.where(AgentSession.agent_type == agent_type)
    if incident_id:
        stmt = stmt.where(AgentSession.incident_id == incident_id)

    stmt = stmt.order_by(AgentSession.created_at.desc()).offset(skip).limit(limit)
    sessions = db.execute(stmt).scalars().all()

    return [AgentSessionRead.model_validate(s) for s in sessions]


def _transition_session(
    db: Session,
    session: AgentSession,
    new_status: str,
    event_type: str,
    message: str,
    actor: str = "system",
    log_metadata: Optional[dict[str, Any]] = None,
) -> AgentSessionRead:
    """Perform a validated lifecycle transition on a session.

    Updates status, sets the corresponding timestamp, appends a log entry,
    builds GraphSyncOutbox records, and commits atomically.
    """
    _validate_transition(session.status, new_status)

    previous_status = session.status
    now = _now()

    # Update status and timestamp
    session.status = new_status
    session.updated_at = now

    # Set the corresponding timestamp for the new status
    if new_status == "running" and previous_status == "paused":
        session.resumed_at = now
    elif new_status == "running" and previous_status == "created":
        session.started_at = now
    else:
        timestamp_field = {
            "paused": "paused_at",
            "stopped": "stopped_at",
            "completed": "completed_at",
            "failed": "failed_at",
        }.get(new_status)
        if timestamp_field:
            setattr(session, timestamp_field, now)

    # Append-only log
    _add_log(
        db,
        session,
        event_type,
        message,
        log_metadata={
            "previous_status": previous_status,
            "new_status": new_status,
            **(log_metadata or {}),
        },
        actor=actor,
    )

    from .governance import audit_action, notify_team
    audit_action(db, team_id=session.team_id, actor_id=db.info.get("actor_id"), action=f"session.{new_status}", resource_type="session", resource_id=session.id, metadata={"previous_status": previous_status, "new_status": new_status})
    if new_status in {"completed", "failed"}:
        notify_team(db, team_id=session.team_id, kind=f"session_{new_status}", title=f"Agent session {new_status}", body=f"Session '{session.name}' {new_status}.", resource_type="session", resource_id=session.id, dedupe_key=f"session:{session.id}:{new_status}")

    db.commit()
    db.refresh(session)

    return AgentSessionRead.model_validate(session)


def start_session(db: Session, session_id: str, actor: str = "system") -> AgentSessionRead:
    """Transition session from 'created' to 'running'."""
    session = _get_session_or_raise(db, session_id)
    return _transition_session(
        db,
        session,
        "running",
        "session_started",
        f"Session '{session.name}' started",
        actor=actor,
    )


def pause_session(db: Session, session_id: str, actor: str = "system") -> AgentSessionRead:
    """Transition session from 'running' to 'paused'."""
    session = _get_session_or_raise(db, session_id)
    return _transition_session(
        db,
        session,
        "paused",
        "session_paused",
        f"Session '{session.name}' paused",
        actor=actor,
    )


def resume_session(db: Session, session_id: str, actor: str = "system") -> AgentSessionRead:
    """Transition session from 'paused' to 'running'."""
    session = _get_session_or_raise(db, session_id)
    return _transition_session(
        db,
        session,
        "running",
        "session_resumed",
        f"Session '{session.name}' resumed",
        actor=actor,
    )


def stop_session(db: Session, session_id: str, actor: str = "system") -> AgentSessionRead:
    """Transition session from 'running' or 'paused' to 'stopped'."""
    session = _get_session_or_raise(db, session_id)
    return _transition_session(
        db,
        session,
        "stopped",
        "session_stopped",
        f"Session '{session.name}' stopped",
        actor=actor,
    )


def complete_session(
    db: Session, session_id: str, actor: str = "system"
) -> AgentSessionRead:
    """Transition session from 'running' to 'completed'."""
    session = _get_session_or_raise(db, session_id)
    return _transition_session(
        db,
        session,
        "completed",
        "session_completed",
        f"Session '{session.name}' completed",
        actor=actor,
    )


def fail_session(
    db: Session,
    session_id: str,
    error_message: Optional[str] = None,
    actor: str = "system",
) -> AgentSessionRead:
    """Transition session from 'running' or 'paused' to 'failed'.

    Validates the transition before modifying any session state.
    """
    session = _get_session_or_raise(db, session_id)
    _validate_transition(session.status, "failed")

    if error_message:
        session.error_message = error_message

    return _transition_session(
        db,
        session,
        "failed",
        "session_failed",
        f"Session '{session.name}' failed"
        + (f": {error_message}" if error_message else ""),
        actor=actor,
        log_metadata={"error_message": error_message},
    )


# ---------------------------------------------------------------------------
# Logs and report
# ---------------------------------------------------------------------------

def get_session_logs(
    db: Session,
    session_id: str,
    skip: int = 0,
    limit: int = 100,
) -> Optional[list[AgentSessionLogRead]]:
    """Retrieve session logs in chronological order. Returns None if session not found."""
    session = db.execute(
        select(AgentSession).where(AgentSession.id == session_id)
    ).scalar_one_or_none()
    if session is None:
        return None

    stmt = (
        select(AgentSessionLog)
        .where(AgentSessionLog.session_id == session_id)
        .order_by(AgentSessionLog.timestamp.asc())
        .offset(skip)
        .limit(limit)
    )
    logs = db.execute(stmt).scalars().all()
    return [
        AgentSessionLogRead(
            id=str(log.id),
            session_id=str(log.session_id),
            event_type=log.event_type,
            message=log.message,
            log_metadata=dict(log.log_metadata) if log.log_metadata else None,
            timestamp=log.timestamp,
        )
        for log in logs
    ]


def get_session_report(db: Session, session_id: str) -> Optional[AgentSessionReport]:
    """Generate a session report summary.

    Returns None if session not found.
    """
    session = db.execute(
        select(AgentSession).where(AgentSession.id == session_id)
    ).scalar_one_or_none()
    if session is None:
        return None

    # Fetch logs once for both count and history
    logs = db.execute(
        select(AgentSessionLog)
        .where(AgentSessionLog.session_id == session_id)
        .order_by(AgentSessionLog.timestamp.asc())
    ).scalars().all()
    count = len(logs)

    # Total duration - ensure timezone-safe calculation
    total_duration = None
    if session.started_at:
        end = (
            session.completed_at
            or session.failed_at
            or session.stopped_at
            or datetime.now(timezone.utc)
        )
        # Ensure both datetimes are timezone-aware for safe subtraction
        started_at = session.started_at
        if started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        total_duration = (end - started_at).total_seconds()

    return AgentSessionReport(
        id=str(session.id),
        agent_type=session.agent_type,
        name=session.name,
        description=session.description,
        status=session.status,
        incident_id=session.incident_id,
        created_at=session.created_at,
        started_at=session.started_at,
        paused_at=session.paused_at,
        resumed_at=session.resumed_at,
        stopped_at=session.stopped_at,
        completed_at=session.completed_at,
        failed_at=session.failed_at,
        updated_at=session.updated_at,
        input_data=session.input_data,
        result_data=session.result_data,
        error_message=session.error_message,
        total_duration_seconds=total_duration,
        log_count=count,
        event_history=[
            AgentSessionLogRead(
                id=str(h.id),
                session_id=str(h.session_id),
                event_type=h.event_type,
                message=h.message,
                log_metadata=dict(h.log_metadata) if h.log_metadata else None,
                timestamp=h.timestamp,
            )
            for h in logs
        ],
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_session_or_raise(db: Session, session_id: str) -> AgentSession:
    """Fetch a session by ID, raising ValueError if not found."""
    session = db.execute(
        select(AgentSession).where(AgentSession.id == session_id)
    ).scalar_one_or_none()
    if session is None:
        raise ValueError(f"Session {session_id} not found")
    return session
