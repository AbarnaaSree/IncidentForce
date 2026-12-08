"""Agent Capability Registry for IncidentForce M4.

Single authoritative source of truth for agent type definitions and
capability contracts.  The registry is in-memory and code-defined: it is
seeded from module-level definitions and does not use the database or
Relate, and it exposes no runtime registration or modification API.

Design constraints
------------------

* **Import-leaf**: this module must not import from ``app.schemas``,
  ``app.services``, ``app.models`` or the graph layer, so that both can
  import it without circular imports.  ``schemas.py`` re-exports
  ``AGENT_TYPES`` from here for M3 compatibility.
* **One source of truth**: agent types and capabilities are defined here
  once.  ``AGENT_TYPES`` lives here; ``schemas.AGENT_TYPES`` is an alias.
* **Contracts are JSON Schema**: input/output contracts are declared as
  JSON Schema (draft-07 subset) fragments.  Actual data validation is
  delegated to the ``jsonschema`` library (``Draft7Validator``), not to
  a hand-written validator, so there is no incomplete validator pretending
  to be full JSON Schema support.
* **Contracts only**: capabilities describe metadata and input/output
  contracts.  There are no executors here — specialized agent execution
  belongs to M5+.
"""

from __future__ import annotations

from typing import Any, Optional

from jsonschema import Draft7Validator
from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Capability contract model
# ---------------------------------------------------------------------------

class CapabilityContract(BaseModel):
    """Declares the JSON Schema (draft-07 subset) boundary of one capability.

    `type`/`required`/`properties`/`additionalProperties` describe the
    top-level schema shape; property values inside ``properties`` are JSON
    Schema sub-schemas (dicts) validated by ``jsonschema`` at call time.
    """

    type: str = "object"
    required: list[str] = Field(default_factory=list)
    properties: dict[str, Any] = Field(default_factory=dict)
    additionalProperties: bool = True

    model_config = ConfigDict(from_attributes=True)


class CapabilityDefinition(BaseModel):
    id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=128)
    description: str = Field(..., min_length=1, max_length=1024)
    agent_type: str = Field(..., min_length=1, max_length=64)
    version: str = Field(..., min_length=1, max_length=32)
    input_schema: CapabilityContract = Field(default_factory=CapabilityContract)
    output_schema: CapabilityContract = Field(default_factory=CapabilityContract)
    required_permissions: list[str] = Field(default_factory=list)
    enabled: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


class AgentTypeDefinition(BaseModel):
    type: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    description: str = Field(..., min_length=1, max_length=1024)
    capabilities: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

class CapabilityRegistry:
    """In-memory registry of agent types and capability contracts.

    Read-only at runtime via the public API; registration helpers exist so
    the module can be seeded (and tested) deterministically.
    """

    def __init__(self) -> None:
        self._agent_types: dict[str, AgentTypeDefinition] = {}
        self._capabilities: dict[str, CapabilityDefinition] = {}
        self._capabilities_by_agent_type: dict[str, list[str]] = {}

    # -- registration ----------------------------------------------------

    def register_agent_type(self, definition: AgentTypeDefinition) -> None:
        """Register an agent type.  Raises ValueError on duplicate type."""
        if definition.type in self._agent_types:
            raise ValueError(f"Agent type '{definition.type}' is already registered")
        self._agent_types[definition.type] = definition
        self._capabilities_by_agent_type.setdefault(definition.type, [])

    def register_capability(self, definition: CapabilityDefinition) -> None:
        """Register a capability contract.

        Raises ValueError on duplicate id, duplicate name (case-insensitive),
        or an unknown referenced agent type.
        """
        if definition.id in self._capabilities:
            raise ValueError(f"Capability id '{definition.id}' is already registered")
        for existing in self._capabilities.values():
            if existing.name.lower() == definition.name.lower():
                raise ValueError(f"Capability name '{definition.name}' is already registered")
        if definition.agent_type not in self._agent_types:
            raise ValueError(
                f"Capability '{definition.id}' references unknown agent type "
                f"'{definition.agent_type}'"
            )
        # Validate JSON Schema contracts at registration time.
        for label, contract in (("input_schema", definition.input_schema), ("output_schema", definition.output_schema)):
            schema = _contract_to_jsonschema(contract)
            try:
                Draft7Validator.check_schema(schema)
            except Exception as exc:  # jsonschema SchemaError subclass
                raise ValueError(
                    f"Capability '{definition.id}' has invalid {label}: {exc}"
                ) from exc
        self._capabilities[definition.id] = definition
        self._capabilities_by_agent_type.setdefault(definition.agent_type, []).append(definition.id)

    # -- lookups ---------------------------------------------------------

    def list_agent_types(self) -> list[AgentTypeDefinition]:
        return sorted(self._agent_types.values(), key=lambda d: d.type)

    def get_agent_type(self, agent_type: str) -> Optional[AgentTypeDefinition]:
        return self._agent_types.get(agent_type)

    def list_capabilities(
        self, agent_type: Optional[str] = None, enabled_only: bool = False
    ) -> list[CapabilityDefinition]:
        result = list(self._capabilities.values())
        if agent_type is not None:
            result = [c for c in result if c.agent_type == agent_type]
        if enabled_only:
            result = [c for c in result if c.enabled]
        return sorted(result, key=lambda c: c.id)

    def get_capability(self, capability_id: str) -> Optional[CapabilityDefinition]:
        return self._capabilities.get(capability_id)

    def get_capabilities_for_agent_type(self, agent_type: str) -> list[CapabilityDefinition]:
        ids = self._capabilities_by_agent_type.get(agent_type, [])
        return [self._capabilities[i] for i in ids if i in self._capabilities]

    def validate_consistency(self) -> None:
        # agent types referenced by capabilities must exist
        for cap in self._capabilities.values():
            if cap.agent_type not in self._agent_types:
                raise ValueError(
                    f"Capability '{cap.id}' references unknown agent type '{cap.agent_type}'"
                )
        # agent-type capability references must resolve to registered capabilities
        for at in self._agent_types.values():
            for cap_id in at.capabilities:
                cap = self._capabilities.get(cap_id)
                if cap is None:
                    raise ValueError(
                        f"Agent type '{at.type}' references unknown capability '{cap_id}'"
                    )
                if cap.agent_type != at.type:
                    raise ValueError(
                        f"Capability '{cap_id}' agent_type '{cap.agent_type}' "
                        f"does not match agent type '{at.type}'"
                    )
        # capabilities_by_agent_type consistency
        for at_type, ids in self._capabilities_by_agent_type.items():
            for cid in ids:
                if cid not in self._capabilities:
                    raise ValueError(f"Stale capability reference '{cid}' for agent type '{at_type}'")

    # -- validation ------------------------------------------------------

    def validate_capability_input(self, capability_id: str, data: Any) -> list[str]:
        """Validate ``data`` against the capability's input contract.

        Returns a list of human-readable error messages (empty = valid).
        Raises ValueError if the capability is unknown or disabled.
        """
        capability = self.get_capability(capability_id)
        if capability is None:
            raise ValueError(f"Capability '{capability_id}' not found")
        if not capability.enabled:
            raise ValueError(f"Capability '{capability_id}' is disabled")
        if not isinstance(data, dict):
            return [f"input must be a JSON object, got {type(data).__name__}"]
        return _validate_json_schema(data, capability.input_schema)

    def validate_capability_permissions(
        self, capability_id: str, granted: list[str]
    ) -> list[str]:
        """Return required permissions missing from ``granted``.

        Raises ValueError if the capability is unknown or disabled.
        """
        capability = self.get_capability(capability_id)
        if capability is None:
            raise ValueError(f"Capability '{capability_id}' not found")
        if not capability.enabled:
            raise ValueError(f"Capability '{capability_id}' is disabled")
        return [p for p in capability.required_permissions if p not in granted]


# ---------------------------------------------------------------------------
# Validation helper
# ---------------------------------------------------------------------------

def _validate_json_schema(instance: Any, contract: CapabilityContract) -> list[str]:
    """Validate an instance against a draft-07 JSON Schema fragment.

    Supported keywords: type, required, properties, additionalProperties,
    items, minLength, maxLength, minimum, maximum, exclusiveMinimum,
    exclusiveMaximum, enum, pattern.  Anything outside that subset is
    ignored — this is a draft-07 subset validator, not full JSON Schema.
    """
    validator = Draft7Validator(_contract_to_jsonschema(contract))
    errors: list[str] = []
    for error in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path)):
        path = "/".join(str(p) for p in error.absolute_path) or "root"
        errors.append(f"{path}: {error.message}")
    return errors


def _contract_to_jsonschema(contract: CapabilityContract) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": contract.type or "object"}
    if contract.required:
        schema["required"] = list(contract.required)
    if contract.properties:
        schema["properties"] = dict(contract.properties)
    if not contract.additionalProperties:
        schema["additionalProperties"] = False
    return schema


# ---------------------------------------------------------------------------
# Seed: M3 agent types + M4 capability contracts
# ---------------------------------------------------------------------------

AGENT_TYPE_DEFINITIONS: list[AgentTypeDefinition] = [
    AgentTypeDefinition(
        type="triage",
        name="Triage Agent",
        description="Classifies incidents, sets severity and priority, and identifies affected services.",
        capabilities=["incident_triage"],
        metadata={"category": "classification"},
    ),
    AgentTypeDefinition(
        type="investigation",
        name="Investigation Agent",
        description="Collects evidence from logs, metrics, alerts, and deployments for incidents.",
        capabilities=["evidence_collection"],
        metadata={"category": "evidence"},
    ),
    AgentTypeDefinition(
        type="rca",
        name="Root Cause Analysis Agent",
        description="Correlates evidence and graph relationships to identify likely root causes.",
        capabilities=["root_cause_identification"],
        metadata={"category": "diagnosis"},
    ),
    AgentTypeDefinition(
        type="resolution",
        name="Resolution Agent",
        description="Recommends safe corrective actions and prepares recovery plans.",
        capabilities=["recovery_recommendations"],
        metadata={"category": "remediation"},
    ),
    AgentTypeDefinition(
        type="communication",
        name="Communication Agent",
        description="Generates incident summaries and status updates.",
        capabilities=["summary_generation"],
        metadata={"category": "communication"},
    ),
    AgentTypeDefinition(
        type="website_monitoring",
        name="Website Monitoring Agent",
        description="Periodically checks website availability via HTTP/HTTPS and creates incidents on failure.",
        capabilities=["website_monitoring"],
        metadata={"category": "monitoring"},
    ),
]

CAPABILITY_DEFINITIONS: list[CapabilityDefinition] = [
    CapabilityDefinition(
        id="incident_triage",
        name="Incident Triage",
        description="Classifies an incident, determines severity and priority, and identifies affected services.",
        agent_type="triage",
        version="1.0.0",
        input_schema=CapabilityContract(
            type="object",
            required=["incident_id"],
            properties={
                "incident_id": {"type": "string", "minLength": 1, "maxLength": 64},
                "severity": {"enum": ["critical", "high", "medium", "low"]},
                "priority": {"enum": ["critical", "high", "medium", "low"]},
                "description": {"type": "string", "maxLength": 1024},
            },
        ),
        output_schema=CapabilityContract(
            type="object",
            properties={
                "severity": {"enum": ["critical", "high", "medium", "low"]},
                "priority": {"enum": ["critical", "high", "medium", "low"]},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "recommended_agents": {"type": "array", "items": {"type": "string"}},
            },
        ),
        required_permissions=["incidents.read"],
        enabled=True,
        metadata={"category": "classification", "executor": "none"},
    ),
    CapabilityDefinition(
        id="evidence_collection",
        name="Evidence Collection",
        description="Collects logs, metrics, alerts, and deployments for an incident within a time window.",
        agent_type="investigation",
        version="1.0.0",
        input_schema=CapabilityContract(
            type="object",
            required=["incident_id"],
            properties={
                "incident_id": {"type": "string", "minLength": 1},
                "lookback_hours": {"type": "integer", "minimum": 1, "maximum": 720},
            },
        ),
        output_schema=CapabilityContract(
            type="object",
            properties={
                "evidence": {"type": "array", "items": {"type": "object"}},
                "timeline": {"type": "array", "items": {"type": "object"}},
            },
        ),
        required_permissions=["incidents.read"],
        enabled=True,
        metadata={"category": "evidence", "executor": "none"},
    ),
    CapabilityDefinition(
        id="root_cause_identification",
        name="Root Cause Identification",
        description="Correlates evidence and graph relationships to identify likely root causes with confidence.",
        agent_type="rca",
        version="1.0.0",
        input_schema=CapabilityContract(
            type="object",
            required=["incident_id", "evidence_ids"],
            properties={
                "incident_id": {"type": "string", "minLength": 1},
                "evidence_ids": {"type": "array", "items": {"type": "string", "minLength": 1}},
            },
        ),
        output_schema=CapabilityContract(
            type="object",
            properties={
                "root_cause_id": {"type": "string", "minLength": 1},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "explanation": {"type": "string", "maxLength": 4096},
            },
        ),
        required_permissions=["incidents.read", "graph.read"],
        enabled=True,
        metadata={"category": "diagnosis", "executor": "none"},
    ),
    CapabilityDefinition(
        id="recovery_recommendations",
        name="Recovery Recommendations",
        description="Retrieves prior resolutions and recommends corrective actions for a root cause.",
        agent_type="resolution",
        version="1.0.0",
        input_schema=CapabilityContract(
            type="object",
            required=["incident_id", "root_cause_id"],
            properties={
                "incident_id": {"type": "string", "minLength": 1},
                "root_cause_id": {"type": "string", "minLength": 1},
            },
        ),
        output_schema=CapabilityContract(
            type="object",
            properties={
                "action_id": {"type": "string", "minLength": 1},
                "requires_approval": {"type": "boolean"},
                "estimated_duration_minutes": {"type": "integer", "minimum": 0},
            },
        ),
        required_permissions=["incidents.read", "actions.execute"],
        enabled=True,
        metadata={"category": "remediation", "executor": "none"},
    ),
    CapabilityDefinition(
        id="summary_generation",
        name="Summary Generation",
        description="Generates an incident summary for a chosen audience.",
        agent_type="communication",
        version="1.0.0",
        input_schema=CapabilityContract(
            type="object",
            required=["incident_id"],
            properties={
                "incident_id": {"type": "string", "minLength": 1},
                "audience": {"enum": ["technical", "executive"]},
            },
        ),
        output_schema=CapabilityContract(
            type="object",
            properties={"summary": {"type": "string", "minLength": 1}},
        ),
        required_permissions=["incidents.read"],
        enabled=True,
        metadata={"category": "communication", "executor": "none"},
    ),
    CapabilityDefinition(
        id="website_monitoring",
        name="Website Monitoring",
        description="Periodically checks website availability via HTTP/HTTPS, records check results, and creates incidents on failure.",
        agent_type="website_monitoring",
        version="1.0.0",
        input_schema=CapabilityContract(
            type="object",
            required=["website_id"],
            properties={
                "website_id": {"type": "string", "minLength": 1, "maxLength": 64},
            },
        ),
        output_schema=CapabilityContract(
            type="object",
            properties={
                "available": {"type": "boolean"},
                "status_code": {"type": "integer", "minimum": 100, "maximum": 599},
                "response_time_ms": {"type": "integer", "minimum": 0},
                "error_category": {"type": "string"},
                "error_message": {"type": "string"},
            },
        ),
        required_permissions=["monitoring.read"],
        enabled=True,
        metadata={"category": "monitoring", "executor": "none"},
    ),
]

REGISTRY = CapabilityRegistry()
for definition in AGENT_TYPE_DEFINITIONS:
    REGISTRY.register_agent_type(definition)
for definition in CAPABILITY_DEFINITIONS:
    REGISTRY.register_capability(definition)

REGISTRY.validate_consistency()

AGENT_TYPES: tuple[str, ...] = tuple(d.type for d in AGENT_TYPE_DEFINITIONS)

__all__ = [
    "CapabilityContract",
    "CapabilityDefinition",
    "AgentTypeDefinition",
    "CapabilityRegistry",
    "REGISTRY",
    "AGENT_TYPES",
    "AGENT_TYPE_DEFINITIONS",
    "CAPABILITY_DEFINITIONS",
]
