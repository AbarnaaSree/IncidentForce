from fastapi.testclient import TestClient

from app.main import app
from app.registry import REGISTRY, CapabilityDefinition

client = TestClient(app)

# register a disabled capability for testing
try:
    REGISTRY.register_capability(
        CapabilityDefinition(
            id="disabled_cap", name="DisabledCap", description="d",
            agent_type="triage", version="1.0.0", enabled=False,
        )
    )
except ValueError:
    pass


def test_list_capabilities():
    r = client.get("/api/v1/capabilities")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_list_capabilities_filter_agent_type():
    r = client.get("/api/v1/capabilities?agent_type=triage")
    assert r.status_code == 200
    assert all(c["agent_type"] == "triage" for c in r.json())


def test_get_capability():
    r = client.get("/api/v1/capabilities/incident_triage")
    assert r.status_code == 200
    assert r.json()["id"] == "incident_triage"


def test_get_capability_unknown():
    r = client.get("/api/v1/capabilities/nope")
    assert r.status_code == 404


def test_list_agent_types():
    r = client.get("/api/v1/capabilities/agents")
    assert r.status_code == 200
    assert any(a["type"] == "triage" for a in r.json())


def test_get_agent_type():
    r = client.get("/api/v1/capabilities/agents/triage")
    assert r.status_code == 200
    assert r.json()["type"] == "triage"


def test_get_agent_type_unknown():
    r = client.get("/api/v1/capabilities/agents/nope")
    assert r.status_code == 404


def test_validate_valid():
    r = client.post("/api/v1/capabilities/incident_triage/validate", json={"data": {"incident_id": "inc-1"}})
    assert r.status_code == 200
    assert r.json()["valid"] is True


def test_validate_invalid():
    r = client.post("/api/v1/capabilities/incident_triage/validate", json={"data": {"incident_id": ""}})
    assert r.status_code == 200
    assert r.json()["valid"] is False


def test_validate_missing():
    r = client.post("/api/v1/capabilities/incident_triage/validate", json={"data": {}})
    assert r.status_code == 200
    assert r.json()["valid"] is False


def test_validate_unknown():
    r = client.post("/api/v1/capabilities/nope/validate", json={"data": {}})
    assert r.status_code == 404


def test_validate_disabled():
    r = client.post("/api/v1/capabilities/disabled_cap/validate", json={"data": {}})
    assert r.status_code == 400


def test_permissions_valid():
    r = client.post("/api/v1/capabilities/incident_triage/permissions/validate", json={"granted": ["incidents.read"]})
    assert r.status_code == 200
    assert r.json()["valid"] is True


def test_permissions_missing():
    r = client.post("/api/v1/capabilities/incident_triage/permissions/validate", json={"granted": []})
    assert r.status_code == 200
    assert r.json()["valid"] is False
    assert "incidents.read" in r.json()["missing"]


def test_route_ordering():
    r = client.get("/api/v1/capabilities/agents")
    assert r.status_code == 200
    # ensure not treated as capability id
    assert isinstance(r.json(), list)
