"""Pydantic v2 schemas for IncidentForce API.

All response schemas use `from_attributes=True` for ORM compatibility.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ServiceBase(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    owner_team: Optional[str] = None
    criticality: str = "medium"
    status: str = "active"

    model_config = ConfigDict(from_attributes=True)


class ServiceRead(ServiceBase):
    created_at: datetime
    updated_at: datetime


class IncidentBase(BaseModel):
    fingerprint: Optional[str] = Field(default=None, min_length=1, max_length=256)
    title: str = Field(..., min_length=1, max_length=256)
    description: Optional[str] = None
    source: str = Field(..., min_length=1, max_length=128)
    service_id: Optional[str] = None
    severity: str = Field(default="medium", pattern="^(critical|high|medium|low)$")
    priority: str = Field(default="medium", pattern="^(critical|high|medium|low)$")
    status: str = Field(default="detected", pattern="^(detected|acknowledged|investigating|identified|awaiting_approval|resolving|resolved|failed)$")


class IncidentCreate(IncidentBase):
    idempotency_key: Optional[str] = Field(default=None, max_length=256)


class IncidentRead(IncidentBase):
    id: UUID
    detected_at: datetime
    resolved_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class IncidentUpdate(BaseModel):
    status: str = Field(
        ...,
        pattern="^(detected|acknowledged|investigating|identified|awaiting_approval|resolving|resolved|failed)$",
    )


class IncidentEventRead(BaseModel):
    id: UUID
    incident_id: UUID
    event_type: str
    actor: str
    timestamp: datetime
    payload: Optional[dict[str, Any]] = None

    model_config = ConfigDict(from_attributes=True)


class GraphSyncOutboxRead(BaseModel):
    id: UUID
    incident_id: UUID
    operation: str
    target_table: str
    target_id: str
    payload: Optional[dict[str, Any]] = None
    status: str
    retry_count: int
    last_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    synced_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ErrorResponse(BaseModel):
    detail: str
    code: str

    model_config = ConfigDict(from_attributes=True)
