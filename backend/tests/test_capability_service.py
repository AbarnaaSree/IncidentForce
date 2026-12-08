import pytest

from app.services import capability_registry as svc
from app.registry import CapabilityDefinition, CapabilityContract, REGISTRY


def test_list_agent_types():
    types = svc.list_agent_types()
    assert len(types) == 6  # five M4 types + website_monitoring (M5)
    assert any(t.type == "triage" for t in types)
    assert any(t.type == "website_monitoring" for t in types)


def test_get_agent_type_existing():
    t = svc.get_agent_type("triage")
    assert t is not None
    assert t.type == "triage"


def test_get_agent_type_unknown():
    assert svc.get_agent_type("nope") is None


def test_list_capabilities_all():
    caps = svc.list_capabilities()
    assert len(caps) >= 5


def test_filter_by_agent_type():
    caps = svc.list_capabilities(agent_type="triage")
    assert any(c.id == "incident_triage" for c in caps)


def test_filter_enabled():
    caps = svc.list_capabilities(enabled_only=True)
    assert len(caps) >= 5


def test_get_capability_existing():
    c = svc.get_capability("incident_triage")
    assert c is not None
    assert c.id == "incident_triage"


def test_get_capability_unknown():
    assert svc.get_capability("nope") is None


def test_capabilities_for_agent_type():
    caps = svc.get_capabilities_for_agent_type("triage")
    assert any(c.id == "incident_triage" for c in caps)


def test_validate_correct_input():
    errors = svc.validate_capability_input("incident_triage", {"incident_id": "inc-1"})
    assert errors == []


def test_validate_invalid_input():
    errors = svc.validate_capability_input("incident_triage", {"incident_id": ""})
    assert errors


def test_validate_missing_required():
    errors = svc.validate_capability_input("incident_triage", {})
    assert errors


def test_validate_wrong_type():
    errors = svc.validate_capability_input("evidence_collection", {"incident_id": 123})
    assert errors


def test_validate_unknown_capability():
    with pytest.raises(ValueError):
        svc.validate_capability_input("nope", {})


def test_validate_disabled_capability():
    try:
        REGISTRY.register_capability(
            CapabilityDefinition(
                id="disabled_cap", name="Disabled", description="d",
                agent_type="triage", version="1.0.0", enabled=False,
            )
        )
    except ValueError:
        pass
    with pytest.raises(ValueError):
        svc.validate_capability_input("disabled_cap", {})


def test_permissions_all_present():
    missing = svc.validate_capability_permissions("incident_triage", ["incidents.read"])
    assert missing == []


def test_permissions_missing():
    missing = svc.validate_capability_permissions("incident_triage", [])
    assert "incidents.read" in missing
