"""Tests for SQLAlchemy models and relationships."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from backend.app.models import (
    Alert,
    GraphSyncOutbox,
    IdempotencyKey,
    Incident,
    IncidentEvent,
    Service,
    Team,
    User,
)


class TestServiceModel:
    def test_create_service(self, db_session):
        svc = Service(
            id="payment",
            name="Payment Service",
            description="Payment processing",
            owner_team="payments",
            criticality="high",
            status="active",
        )
        db_session.add(svc)
        db_session.commit()
        db_session.refresh(svc)

        assert svc.id == "payment"
        assert svc.name == "Payment Service"
        assert svc.criticality == "high"
        assert svc.status == "active"
        assert svc.created_at is not None
        assert svc.updated_at is not None

    def test_service_id_primary_key(self, db_session):
        svc1 = Service(id="svc1", name="Svc1", criticality="high")
        svc2 = Service(id="svc1", name="Svc1-Dup", criticality="low")
        db_session.add(svc1)
        db_session.commit()
        db_session.add(svc2)
        with pytest.raises(Exception):
            db_session.commit()


class TestIncidentModel:
    def test_create_incident(self, db_session):
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        inc = Incident(
            fingerprint="fp-123",
            title="Test Incident",
            description="A test incident",
            source="monitoring",
            service_id="payment",
            severity="high",
            priority="high",
            status="detected",
        )
        db_session.add(inc)
        db_session.commit()
        db_session.refresh(inc)

        assert inc.fingerprint == "fp-123"
        assert inc.title == "Test Incident"
        assert inc.severity == "high"
        assert inc.status == "detected"
        assert inc.service_id == "payment"
        assert inc.detected_at is not None

    def test_incident_fingerprint_unique_within_team(self, db_session):
        user = User(email="model-fingerprint@example.com", display_name="Model", password_hash="unused")
        db_session.add(user)
        db_session.flush()
        team = Team(name="Fingerprint team", created_by=user.id)
        db_session.add(team)
        db_session.flush()
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        inc1 = Incident(fingerprint="fp-dup", title="Inc1", source="m", service_id="payment", team_id=team.id)
        inc2 = Incident(fingerprint="fp-dup", title="Inc2", source="m", service_id="payment", team_id=team.id)
        db_session.add(inc1)
        db_session.commit()
        db_session.add(inc2)
        with pytest.raises(IntegrityError):
            db_session.commit()


class TestAlertModel:
    def test_create_alert(self, db_session):
        inc = Incident(fingerprint="fp-alert", title="Inc", source="m")
        db_session.add(inc)
        db_session.commit()

        alert = Alert(
            source="monitoring",
            metric="cpu_usage",
            threshold="80%",
            value="95%",
            severity="high",
            incident_id=inc.id,
        )
        db_session.add(alert)
        db_session.commit()
        db_session.refresh(alert)

        assert alert.source == "monitoring"
        assert alert.metric == "cpu_usage"
        assert alert.severity == "high"
        assert alert.incident_id == inc.id


class TestIncidentEventModel:
    def test_create_incident_event(self, db_session):
        inc = Incident(fingerprint="fp-event", title="Inc", source="m")
        db_session.add(inc)
        db_session.commit()

        event = IncidentEvent(
            incident_id=inc.id,
            event_type="incident_created",
            actor="system",
            payload={"key": "value"},
        )
        db_session.add(event)
        db_session.commit()
        db_session.refresh(event)

        assert event.event_type == "incident_created"
        assert event.actor == "system"
        assert event.payload == {"key": "value"}
        assert event.incident_id == inc.id


class TestGraphSyncOutboxModel:
    def test_create_outbox(self, db_session):
        inc = Incident(fingerprint="fp-outbox", title="Inc", source="m")
        db_session.add(inc)
        db_session.commit()

        outbox = GraphSyncOutbox(
            incident_id=inc.id,
            operation="create_node",
            target_table="Incident",
            target_id=str(inc.id),
            payload={"label": "Incident"},
            status="pending",
            retry_count=0,
        )
        db_session.add(outbox)
        db_session.commit()
        db_session.refresh(outbox)

        assert outbox.status == "pending"
        assert outbox.retry_count == 0
        assert outbox.created_at is not None

    def test_outbox_status_transitions(self, db_session):
        inc = Incident(fingerprint="fp-outbox2", title="Inc", source="m")
        db_session.add(inc)
        db_session.commit()

        outbox = GraphSyncOutbox(
            incident_id=inc.id,
            operation="create_node",
            target_table="Incident",
            target_id=str(inc.id),
            status="pending",
        )
        db_session.add(outbox)
        db_session.commit()

        outbox.status = "synced"
        from datetime import datetime, timezone
        outbox.synced_at = datetime.now(timezone.utc)
        db_session.commit()
        db_session.refresh(outbox)

        assert outbox.status == "synced"
        assert outbox.synced_at is not None


class TestIdempotencyKeyModel:
    def test_create_idempotency_key(self, db_session):
        inc = Incident(fingerprint="fp-idem", title="Inc", source="m")
        db_session.add(inc)
        db_session.commit()

        key = IdempotencyKey(key="idem-key-1", incident_id=inc.id)
        db_session.add(key)
        db_session.commit()
        db_session.refresh(key)

        assert key.key == "idem-key-1"
        assert key.incident_id == inc.id

    def test_idempotency_key_unique(self, db_session):
        key1 = IdempotencyKey(key="idem-dup")
        key2 = IdempotencyKey(key="idem-dup")
        db_session.add(key1)
        db_session.commit()
        db_session.add(key2)
        with pytest.raises(Exception):
            db_session.commit()


class TestRelationships:
    def test_incident_service_relationship(self, db_session):
        svc = Service(id="svc-rel", name="SvcRel", criticality="high")
        db_session.add(svc)
        db_session.commit()

        inc = Incident(
            fingerprint="fp-rel", title="IncRel", source="m", service_id="svc-rel"
        )
        db_session.add(inc)
        db_session.commit()
        db_session.refresh(inc)

        assert inc.service is not None
        assert inc.service.id == "svc-rel"
        assert inc.service.name == "SvcRel"

    def test_incident_events_relationship(self, db_session):
        inc = Incident(fingerprint="fp-events", title="IncEvents", source="m")
        db_session.add(inc)
        db_session.commit()

        e1 = IncidentEvent(incident_id=inc.id, event_type="e1", actor="sys")
        e2 = IncidentEvent(incident_id=inc.id, event_type="e2", actor="sys")
        db_session.add_all([e1, e2])
        db_session.commit()
        db_session.refresh(inc)

        assert len(inc.events) == 2
        assert inc.events[0].event_type == "e1"
        assert inc.events[1].event_type == "e2"

    def test_incident_alerts_relationship(self, db_session):
        inc = Incident(fingerprint="fp-alerts", title="IncAlerts", source="m")
        db_session.add(inc)
        db_session.commit()

        a1 = Alert(
            source="m", metric="m1", threshold="t1", value="v1", severity="high",
            incident_id=inc.id,
        )
        db_session.add(a1)
        db_session.commit()
        db_session.refresh(inc)

        assert len(inc.alerts) == 1
        assert inc.alerts[0].metric == "m1"

    def test_incident_graph_sync_outbox_relationship(self, db_session):
        inc = Incident(fingerprint="fp-gso", title="IncGSO", source="m")
        db_session.add(inc)
        db_session.commit()

        gso = GraphSyncOutbox(
            incident_id=inc.id,
            operation="create_node",
            target_table="Incident",
            target_id=str(inc.id),
            status="pending",
        )
        db_session.add(gso)
        db_session.commit()
        db_session.refresh(inc)

        assert len(inc.graph_sync_outbox) == 1
        assert inc.graph_sync_outbox[0].operation == "create_node"
