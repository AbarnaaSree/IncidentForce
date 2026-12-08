"""Capability registry service for IncidentForce M4."""

from __future__ import annotations

from typing import Any, Optional

from ..registry import REGISTRY
from ..schemas import (
    AgentTypeRead,
    CapabilityRead,
)


def list_agent_types() -> list[AgentTypeRead]:
    return [
        AgentTypeRead(
            type=d.type, name=d.name, description=d.description,
            capabilities=list(d.capabilities), metadata=dict(d.metadata),
        )
        for d in REGISTRY.list_agent_types()
    ]


def get_agent_type(agent_type: str) -> Optional[AgentTypeRead]:
    d = REGISTRY.get_agent_type(agent_type)
    if d is None:
        return None
    return AgentTypeRead(
        type=d.type, name=d.name, description=d.description,
        capabilities=list(d.capabilities), metadata=dict(d.metadata),
    )


def list_capabilities(
    agent_type: Optional[str] = None, enabled_only: bool = False
) -> list[CapabilityRead]:
    out = []
    for c in REGISTRY.list_capabilities(agent_type=agent_type, enabled_only=enabled_only):
        out.append(CapabilityRead(
            id=c.id, name=c.name, description=c.description, agent_type=c.agent_type,
            version=c.version,
            input_schema=_contract_to_dict(c.input_schema),
            output_schema=_contract_to_dict(c.output_schema),
            required_permissions=list(c.required_permissions),
            enabled=c.enabled, metadata=dict(c.metadata),
        ))
    return out


def get_capability(capability_id: str) -> Optional[CapabilityRead]:
    c = REGISTRY.get_capability(capability_id)
    if c is None:
        return None
    return CapabilityRead(
        id=c.id, name=c.name, description=c.description, agent_type=c.agent_type,
        version=c.version,
        input_schema=_contract_to_dict(c.input_schema),
        output_schema=_contract_to_dict(c.output_schema),
        required_permissions=list(c.required_permissions),
        enabled=c.enabled, metadata=dict(c.metadata),
    )


def get_capabilities_for_agent_type(agent_type: str) -> list[CapabilityRead]:
    return [
        CapabilityRead(
            id=c.id, name=c.name, description=c.description, agent_type=c.agent_type,
            version=c.version,
            input_schema=_contract_to_dict(c.input_schema),
            output_schema=_contract_to_dict(c.output_schema),
            required_permissions=list(c.required_permissions),
            enabled=c.enabled, metadata=dict(c.metadata),
        )
        for c in REGISTRY.get_capabilities_for_agent_type(agent_type)
    ]


def validate_capability_input(capability_id: str, data: Any) -> list[str]:
    return REGISTRY.validate_capability_input(capability_id, data)


def validate_capability_permissions(capability_id: str, granted: list[str]) -> list[str]:
    return REGISTRY.validate_capability_permissions(capability_id, granted)


def _contract_to_dict(contract) -> dict[str, Any]:
    from ..registry import _contract_to_jsonschema
    return _contract_to_jsonschema(contract)
