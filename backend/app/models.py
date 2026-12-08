"""SQLAlchemy models for IncidentForce application database.

Core models for M2:
- Service
- Incident
- Alert
- IncidentEvent
- GraphSyncOutbox
- IdempotencyKey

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
