"""SQLAlchemy models for IncidentForce application database.

Core models for M2:
- Service
- Incident
- Alert
- IncidentEvent
- GraphSyncOutbox
- IdempotencyKey

M3 additions:
- AgentSession — generic agent session lifecycle record
- AgentSessionLog — append-only session log entries

Relate graph memory (nodes/edges) is separate and managed by the M1 Relate layer.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, List, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .database import Base


class Service(Base):
    __tablename__ = "services"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    owner_team: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    criticality: Mapped[str] = mapped_column(String, nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    incidents: Mapped[List["Incident"]] = relationship(
        back_populates="service", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Service(id={self.id!r}, name={self.name!r})>"


class Incident(Base):
    __tablename__ = "incidents"

    id: Mapped[uuid.UUID] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4())
    )
    fingerprint: Mapped[str] = mapped_column(String, unique=True, index=True, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    service_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("services.id"), nullable=True, index=True
    )
    severity: Mapped[str] = mapped_column(String, nullable=False, default="medium")
    priority: Mapped[str] = mapped_column(String, nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String, nullable=False, default="detected")
    detected_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    service: Mapped[Optional["Service"]] = relationship(
        back_populates="incidents", lazy="joined"
    )
    events: Mapped[List["IncidentEvent"]] = relationship(
        back_populates="incident",
        cascade="all, delete-orphan",
        order_by="IncidentEvent.timestamp",
    )
    alerts: Mapped[List["Alert"]] = relationship(
        back_populates="incident",
        cascade="all, delete-orphan",
    )
    graph_sync_outbox: Mapped[List["GraphSyncOutbox"]] = relationship(
        back_populates="incident",
        cascade="all, delete-orphan",
        order_by="GraphSyncOutbox.created_at",
    )

    def __repr__(self) -> str:
        return f"<Incident(id={self.id!r}, fingerprint={self.fingerprint!r}, status={self.status!r})>"


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[uuid.UUID] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4())
    )
    source: Mapped[str] = mapped_column(String, nullable=False)
    metric: Mapped[str] = mapped_column(String, nullable=False)
    threshold: Mapped[str] = mapped_column(String, nullable=False)
    value: Mapped[str] = mapped_column(String, nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    severity: Mapped[str] = mapped_column(String, nullable=False, default="medium")
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        String, ForeignKey("incidents.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    incident: Mapped[Optional["Incident"]] = relationship(
        back_populates="alerts", lazy="joined"
    )

    def __repr__(self) -> str:
        return f"<Alert(id={self.id!r}, source={self.source!r}, metric={self.metric!r})>"


class IncidentEvent(Base):
    __tablename__ = "incident_events"

    id: Mapped[uuid.UUID] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4())
    )
    incident_id: Mapped[uuid.UUID] = mapped_column(
        String, ForeignKey("incidents.id"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String, nullable=False)
    actor: Mapped[str] = mapped_column(String, nullable=False, default="system")
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    incident: Mapped["Incident"] = relationship(back_populates="events")

    def __repr__(self) -> str:
        return f"<IncidentEvent(id={self.id!r}, event_type={self.event_type!r})>"


class GraphSyncOutbox(Base):
    __tablename__ = "graph_sync_outbox"

    id: Mapped[uuid.UUID] = mapped_column(
        String, primary_key=True, default=lambda: str(uuid.uuid4())
    )
    incident_id: Mapped[uuid.UUID] = mapped_column(
        String, ForeignKey("incidents.id"), nullable=False, index=True
    )
    operation: Mapped[str] = mapped_column(String, nullable=False)
    target_table: Mapped[str] = mapped_column(String, nullable=False)
    target_id: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    incident: Mapped["Incident"] = relationship(back_populates="graph_sync_outbox")

    def __repr__(self) -> str:
        return f"<GraphSyncOutbox(id={self.id!r}, status={self.status!r}, operation={self.operation!r})>"


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        String, ForeignKey("incidents.id"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )

    incident: Mapped[Optional["Incident"]] = relationship(backref="idempotency_key")

    def __repr__(self) -> str:
        return f"<IdempotencyKey(key={self.key!r})>"


# ---------------------------------------------------------------------------
# M3: Agent Session Management
# ---------------------------------------------------------------------------

VALID_SESSION_STATUSES = (
    "created",
    "running",
    "paused",
    "stopped",
    "completed",
    "failed",
)

SESSION_TRANSITIONS = {
    "created": {"running"},
    "running": {"paused", "stopped", "completed", "failed"},
    "paused": {"running", "stopped", "failed"},
    "stopped": set(),
    "completed": set(),
    "failed": set(),
}

TERMINAL_STATUSES = {"stopped", "completed", "failed"}


class AgentSession(Base):
    """Generic agent session lifecycle record.

    One execution or work instance belonging to an agent. Future agents
    (triage, investigation, RCA, resolution, communication) all share this
    session management infrastructure.
    """

    __tablename__ = "agent_sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    agent_type: Mapped[str] = mapped_column(String, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="created", index=True)
    incident_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("incidents.id"), nullable=True, index=True
    )
    input_data: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    result_data: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    paused_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    resumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    stopped_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    failed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    incident: Mapped[Optional["Incident"]] = relationship(backref="agent_sessions")
    logs: Mapped[List["AgentSessionLog"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="AgentSessionLog.timestamp",
    )

    def __repr__(self) -> str:
        return f"<AgentSession(id={self.id!r}, agent_type={self.agent_type!r}, status={self.status!r})>"


class AgentSessionLog(Base):
    """Append-only session log entry.

    Every lifecycle transition and agent activity is recorded here. Logs are
    never overwritten when a session changes state.
    """

    __tablename__ = "agent_session_logs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id: Mapped[str] = mapped_column(
        String, ForeignKey("agent_sessions.id"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String, nullable=False, index=True)
    message: Mapped[str] = mapped_column(String, nullable=False)
    log_metadata: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), nullable=False, index=True
    )

    session: Mapped["AgentSession"] = relationship(back_populates="logs")

    def __repr__(self) -> str:
        return f"<AgentSessionLog(id={self.id!r}, session_id={self.session_id!r}, event_type={self.event_type!r})>"



class Website(Base):
    __tablename__ = "websites"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String, nullable=False, index=True)
    url: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(default=True, nullable=False)
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    expected_status_codes: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    expected_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="unknown")
    last_check_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_success_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    checks: Mapped[List["WebsiteCheck"]] = relationship(back_populates="website", cascade="all, delete-orphan")


class WebsiteCheck(Base):
    __tablename__ = "website_checks"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    website_id: Mapped[str] = mapped_column(String, ForeignKey("websites.id"), nullable=False, index=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False, index=True)
    status_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_time_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    available: Mapped[bool] = mapped_column(default=False, nullable=False)
    error_category: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    website: Mapped["Website"] = relationship(back_populates="checks")
