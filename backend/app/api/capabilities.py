"""Capability registry API routes for IncidentForce M4."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..schemas import (
    AgentTypeRead,
    CapabilityRead,
    CapabilityValidationRequest,
    CapabilityValidationResult,
    PermissionValidationRequest,
    PermissionValidationResult,
)
from ..services import capability_registry as svc

router = APIRouter()


@router.get("/capabilities", response_model=list[CapabilityRead])
def list_capabilities(
    agent_type: str | None = Query(default=None),
    enabled_only: bool = Query(default=False),
):
    return svc.list_capabilities(agent_type=agent_type, enabled_only=enabled_only)


@router.get("/capabilities/agents", response_model=list[AgentTypeRead])
def list_agent_types():
    return svc.list_agent_types()


@router.get("/capabilities/agents/{agent_type}", response_model=AgentTypeRead)
def get_agent_type(agent_type: str):
    result = svc.get_agent_type(agent_type)
    if result is None:
        raise HTTPException(status_code=404, detail="Agent type not found")
    # include capabilities? Return capabilities list only ids; add capabilities objects via separate? Keep ids.
    return result


@router.get("/capabilities/{capability_id}", response_model=CapabilityRead)
def get_capability(capability_id: str):
    result = svc.get_capability(capability_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Capability not found")
    return result


@router.post("/capabilities/{capability_id}/validate", response_model=CapabilityValidationResult)
def validate_capability(capability_id: str, req: CapabilityValidationRequest):
    try:
        errors = svc.validate_capability_input(capability_id, req.data)
    except ValueError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc) else 400, detail=str(exc))
    return CapabilityValidationResult(valid=not errors, errors=errors)


@router.post("/capabilities/{capability_id}/permissions/validate", response_model=PermissionValidationResult)
def validate_permissions(capability_id: str, req: PermissionValidationRequest):
    try:
        missing = svc.validate_capability_permissions(capability_id, req.granted)
    except ValueError as exc:
        raise HTTPException(status_code=404 if "not found" in str(exc) else 400, detail=str(exc))
    return PermissionValidationResult(missing=missing, valid=not missing)
