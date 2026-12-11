"""Tests for incident API routes."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.app.database import SessionLocal
from backend.app.models import Incident, Service
from backend.app.services.ingestion import compute_fingerprint
from sqlalchemy import select


def _seed_services(db_session):
    """Seed reference services in the test database."""
    for svc_id, svc_name, crit in [
        ("database", "Database Service", "high"),
        ("payment", "Payment Service", "high"),
        ("orders", "Orders Service", "high"),
    ]:
        existing = db_session.execute(
            select(Service).where(Service.id == svc_id)
        ).scalar_one_or_none()
        if existing is None:
            db_session.add(
                Service(
                    id=svc_id,
                    name=svc_name,
                    description=f"Simulated {svc_name}",
                    owner_team="platform",
                    criticality=crit,
                    status="active",
                )
            )
    db_session.commit()


def _create_incident_via_api(client: TestClient, fingerprint: str, title: str, service_id: str = "payment") -> dict:
    return client.post(
        "/api/v1/incidents",
        json={
            "fingerprint": fingerprint,
            "title": title,
            "description": "API test incident",
            "source": "monitoring",
            "service_id": service_id,
            "severity": "high",
            "priority": "high",
        },
    )


class TestIncidentAPI:
    def test_create_incident(self, client: TestClient, db_session):
        _seed_services(db_session)
        fp = compute_fingerprint("monitoring", "payment", "API Incident 1")
        resp = _create_incident_via_api(client, fp, "API Incident 1")
        assert resp.status_code == 201, f"Expected 201, got {resp.status_code}: {resp.text}"
        data = resp.json()
        assert data["fingerprint"] == fp
        assert data["title"] == "API Incident 1"
        assert data["status"] == "detected"
        assert data["service_id"] == "payment"
        assert "id" in data

    def test_create_incident_duplicate(self, client: TestClient, db_session):
        _seed_services(db_session)
        fp = compute_fingerprint("monitoring", "payment", "First")
        _create_incident_via_api(client, fp, "First")
        # Same fingerprint and title = duplicate
        resp = _create_incident_via_api(client, fp, "First")
        assert resp.status_code == 200
        data = resp.json()
        first_resp = _create_incident_via_api(client, fp, "First")
        first_data = first_resp.json()
        assert data["id"] == first_data["id"]

    def test_list_incidents(self, client: TestClient, db_session):
        _seed_services(db_session)
        fp1 = compute_fingerprint("monitoring", "payment", "List 1")
        fp2 = compute_fingerprint("monitoring", "payment", "List 2")
        _create_incident_via_api(client, fp1, "List 1")
        _create_incident_via_api(client, fp2, "List 2")
        resp = client.get("/api/v1/incidents")
        assert resp.status_code == 200
        data = resp.json()
        fingerprints = {d["fingerprint"] for d in data}
        assert fp1 in fingerprints
        assert fp2 in fingerprints

    def test_list_incidents_pagination(self, client: TestClient, db_session):
        _seed_services(db_session)
        _create_incident_via_api(client, compute_fingerprint("m", "payment", "Pag 1"), "Pag 1")
        _create_incident_via_api(client, compute_fingerprint("m", "payment", "Pag 2"), "Pag 2")
        _create_incident_via_api(client, compute_fingerprint("m", "payment", "Pag 3"), "Pag 3")
        resp = client.get("/api/v1/incidents?skip=0&limit=2")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2

    def test_list_incidents_filter_status(self, client: TestClient, db_session):
        _seed_services(db_session)
        _create_incident_via_api(client, compute_fingerprint("m", "payment", "Filter 1"), "Filter 1")
        resp = client.get("/api/v1/incidents?status=detected")
        assert resp.status_code == 200
        data = resp.json()
        assert all(d["status"] == "detected" for d in data)

    def test_get_incident_by_id(self, client: TestClient, db_session):
        _seed_services(db_session)
        create_resp = _create_incident_via_api(client, compute_fingerprint("m", "payment", "Get 1"), "Get 1")
        incident_id = create_resp.json()["id"]
        resp = client.get(f"/api/v1/incidents/{incident_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == incident_id
        assert data["title"] == "Get 1"

    def test_get_incident_not_found(self, client: TestClient):
        resp = client.get("/api/v1/incidents/00000000-0000-0000-0000-000000000000")
        assert resp.status_code == 404

    def test_get_incident_events(self, client: TestClient, db_session):
        _seed_services(db_session)
        create_resp = _create_incident_via_api(client, compute_fingerprint("m", "payment", "Events 1"), "Events 1")
        incident_id = create_resp.json()["id"]
        resp = client.get(f"/api/v1/incidents/{incident_id}/events")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 1
        assert data[0]["event_type"] == "incident_created"

    def test_get_incident_events_not_found(self, client: TestClient):
        resp = client.get("/api/v1/incidents/00000000-0000-0000-0000-000000000000/events")
        assert resp.status_code == 404

    def test_status_transition_valid(self, client: TestClient, db_session):
        _seed_services(db_session)
        fp = compute_fingerprint("m", "payment", "Transition 1")
        create_resp = _create_incident_via_api(client, fp, "Transition 1")
        incident_id = create_resp.json()["id"]

        transitions = [
            "acknowledged",
            "investigating",
            "identified",
            "awaiting_approval",
            "resolving",
            "resolved",
        ]
        for status in transitions:
            resp = client.patch(
                f"/api/v1/incidents/{incident_id}/status",
                json={"status": status},
            )
            assert resp.status_code == 200, f"Transition to {status} failed: {resp.text}"

    def test_status_transition_invalid(self, client: TestClient, db_session):
        _seed_services(db_session)
        fp = compute_fingerprint("m", "payment", "Invalid")
        create_resp = _create_incident_via_api(client, fp, "Invalid")
        incident_id = create_resp.json()["id"]

        # detected -> resolving is invalid
        resp = client.patch(
            f"/api/v1/incidents/{incident_id}/status",
            json={"status": "resolving"},
        )
        assert resp.status_code == 409

    def test_status_transition_resolved_terminal(self, client: TestClient, db_session):
        _seed_services(db_session)
        fp = compute_fingerprint("m", "payment", "Terminal")
        create_resp = _create_incident_via_api(client, fp, "Terminal")
        incident_id = create_resp.json()["id"]

        # Move through full lifecycle to resolved
        transitions = [
            "acknowledged",
            "investigating",
            "identified",
            "awaiting_approval",
            "resolving",
            "resolved",
        ]
        for status in transitions:
            resp = client.patch(
                f"/api/v1/incidents/{incident_id}/status",
                json={"status": status},
            )
            assert resp.status_code == 200, f"Transition to {status} failed: {resp.text}"

        # resolved -> anything should fail
        resp = client.patch(
            f"/api/v1/incidents/{incident_id}/status",
            json={"status": "investigating"},
        )
        assert resp.status_code == 409

    def test_cors_preflight_incidents(self, client: TestClient):
        """CORS preflight OPTIONS request for incidents endpoint."""
        # Send OPTIONS preflight request with proper browser-like headers
        resp = client.options(
            "/api/v1/incidents?limit=50",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        # Verify preflight succeeded
        assert resp.status_code == 200
        # Verify CORS headers are present and correct
        assert resp.headers["access-control-allow-origin"] == "http://localhost:5173"
        assert "GET" in resp.headers["access-control-allow-methods"]
        allowed_headers = resp.headers["access-control-allow-headers"].lower()

        assert "authorization" in allowed_headers
        assert "content-type" in allowed_headers
        assert "access-control-allow-methods" in resp.headers
        assert "access-control-allow-headers" in resp.headers


    def test_duplicate_submission_no_duplicate_incidents(self, client: TestClient, db_session):
        _seed_services(db_session)
        fp = compute_fingerprint("monitoring", "payment", "No Dup")
        resp1 = _create_incident_via_api(client, fp, "No Dup")
        # Same fingerprint and title = duplicate
        resp2 = _create_incident_via_api(client, fp, "No Dup")
        assert resp1.json()["id"] == resp2.json()["id"]

        # Verify only one incident exists with this fingerprint
        list_resp = client.get("/api/v1/incidents")
        matching = [d for d in list_resp.json() if d["fingerprint"] == fp]
        assert len(matching) == 1
