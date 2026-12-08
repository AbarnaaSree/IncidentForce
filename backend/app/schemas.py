"""Pydantic v2 schemas for IncidentForce API.

All response schemas use `from_attributes=True` for ORM compatibility.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from .registry import AGENT_TYPES  # noqa: F401  (compatibility re-export)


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


# ---------------------------------------------------------------------------
# M3: Agent Session Schemas
# ---------------------------------------------------------------------------

VALID_SESSION_STATUSES = ("created", "running", "paused", "stopped", "completed", "failed")


class AgentSessionBase(BaseModel):
    agent_type: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=256)
    description: Optional[str] = Field(default=None, max_length=1024)
    incident_id: Optional[str] = Field(default=None, max_length=64)
    input_data: Optional[dict[str, Any]] = Field(default=None)

    model_config = ConfigDict(from_attributes=True)


class AgentSessionCreate(AgentSessionBase):
    pass


class AgentSessionRead(AgentSessionBase):
    id: str
    status: str
    error_message: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    paused_at: Optional[datetime] = None
    resumed_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    failed_at: Optional[datetime] = None
    updated_at: datetime
    result_data: Optional[dict[str, Any]] = None

    model_config = ConfigDict(from_attributes=True)


class AgentSessionLogRead(BaseModel):
    id: str
    session_id: str
    event_type: str
    message: str
    log_metadata: Optional[dict[str, Any]] = Field(default=None, alias="metadata")
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    @field_serializer("log_metadata")
    def _serialize_metadata(self, v):
        if v is None:
            return None
        if isinstance(v, dict):
            return dict(v)
        return v


class AgentSessionReport(BaseModel):
    id: str
    agent_type: str
    name: str
    description: Optional[str] = None
    status: str
    incident_id: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    paused_at: Optional[datetime] = None
    resumed_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    failed_at: Optional[datetime] = None
    updated_at: datetime
    input_data: Optional[dict[str, Any]] = None
    result_data: Optional[dict[str, Any]] = None
    error_message: Optional[str] = None
    total_duration_seconds: Optional[float] = None
    log_count: int = 0
    event_history: list[AgentSessionLogRead] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------- #
# M5: Website Monitoring Schemas                                              #
# --------------------------------------------------------------------------- #

class WebsiteBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    url: str = Field(..., min_length=1, max_length=2048)
    description: Optional[str] = Field(default=None, max_length=4096)
    enabled: bool = True
    interval_seconds: int = Field(default=60, ge=1, le=86400)
    timeout_seconds: int = Field(default=10, ge=1, le=300)
    expected_status_codes: Optional[list[int]] = Field(default=None)
    expected_content: Optional[str] = Field(default=None, max_length=4096)


class WebsiteCreate(WebsiteBase):
    pass


class WebsiteUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    url: Optional[str] = Field(default=None, min_length=1, max_length=2048)
    description: Optional[str] = Field(default=None, max_length=4096)
    enabled: Optional[bool] = None
    interval_seconds: Optional[int] = Field(default=None, ge=1, le=86400)
    timeout_seconds: Optional[int] = Field(default=None, ge=1, le=300)
    expected_status_codes: Optional[list[int]] = Field(default=None)
    expected_content: Optional[str] = Field(default=None, max_length=4096)


class WebsiteRead(WebsiteBase):
    id: str
    status: str
    last_check_at: Optional[datetime] = None
    last_success_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WebsiteCheckRead(BaseModel):
    id: str
    website_id: str
    checked_at: datetime
    status_code: Optional[int] = None
    response_time_ms: Optional[int] = None
    available: bool
    error_category: Optional[str] = None
    error_message: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class CheckResultRead(BaseModel):
    available: bool
    status_code: Optional[int] = None
    response_time_ms: Optional[int] = None
    error_category: Optional[str] = None
    error_message: Optional[str] = None


class SessionTransition(BaseModel):
    """Request body for session lifecycle transitions.

    No body fields are required; the transition type is in the URL path.
    """

# ---------------------------------------------------------------------------
# M4: Capability Registry Schemas
# ---------------------------------------------------------------------------

class AgentTypeRead(BaseModel):
    type: str
    name: str
    description: str
    capabilities: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CapabilityRead(BaseModel):
    id: str
    name: str
    description: str
    agent_type: str
    version: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    required_permissions: list[str] = Field(default_factory=list)
    enabled: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class CapabilityValidationRequest(BaseModel):
    data: dict[str, Any] = Field(default_factory=dict)


class CapabilityValidationResult(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)


class PermissionValidationRequest(BaseModel):
    granted: list[str] = Field(default_factory=list)


class PermissionValidationResult(BaseModel):
    missing: list[str] = Field(default_factory=list)
    valid: bool
