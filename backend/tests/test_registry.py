import pytest

from app.registry import (
    AgentTypeDefinition,
    CapabilityDefinition,
    CapabilityContract,
    CapabilityRegistry,
)


def test_unknown_capability_reference_agent_type():
    reg = CapabilityRegistry()
    reg.register_agent_type(AgentTypeDefinition(type="triage", name="T", description="d"))
    cap = CapabilityDefinition(
        id="cap", name="Cap", description="d", agent_type="ghost", version="1.0.0"
    )
    with pytest.raises(ValueError, match="unknown agent type"):
        reg.register_capability(cap)


def test_inconsistent_agent_type_capability_reference():
    reg = CapabilityRegistry()
    reg.register_agent_type(
        AgentTypeDefinition(type="triage", name="T", description="d", capabilities=["missing_cap"])
    )
    with pytest.raises(ValueError, match="unknown capability"):
        reg.validate_consistency()


def test_invalid_input_schema_rejected():
    reg = CapabilityRegistry()
    reg.register_agent_type(AgentTypeDefinition(type="triage", name="T", description="d"))
    cap = CapabilityDefinition(
        id="cap",
        name="Cap",
        description="d",
        agent_type="triage",
        version="1.0.0",
        input_schema=CapabilityContract(properties={"x": {"type": "not-a-type"}}),
    )
    # check_schema may not reject arbitrary type strings; use a truly invalid schema
    bad = CapabilityDefinition(
        id="cap2",
        name="Cap2",
        description="d",
        agent_type="triage",
        version="1.0.0",
        input_schema=CapabilityContract(properties={"x": {"type": "string", "minLength": "abc"}}),
    )
    with pytest.raises(ValueError, match="invalid input_schema"):
        reg.register_capability(bad)


def test_valid_registration_and_consistency():
    reg = CapabilityRegistry()
    reg.register_agent_type(
        AgentTypeDefinition(type="triage", name="T", description="d", capabilities=["cap"])
    )
    reg.register_capability(
        CapabilityDefinition(id="cap", name="Cap", description="d", agent_type="triage", version="1.0.0")
    )
    reg.validate_consistency()
    assert reg.get_capability("cap") is not None
