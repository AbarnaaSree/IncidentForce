"""Tests for database engine, session lifecycle, and table creation."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from backend.app.database import create_db_and_tables, engine, SessionLocal
from backend.app.models import (
    Alert,
    GraphSyncOutbox,
    IdempotencyKey,
    Incident,
    IncidentEvent,
    Service,
)


class TestDatabaseEngine:
    def test_engine_creation(self):
        assert engine is not None
        assert engine.url is not None

    def test_create_db_and_tables(self):
        create_db_and_tables()
        inspector = inspect(engine)
        table_names = inspector.get_table_names()
        expected_tables = {
            "services",
            "incidents",
            "alerts",
            "incident_events",
            "graph_sync_outbox",
            "idempotency_keys",
        }
        for expected in expected_tables:
            assert expected in table_names, f"Missing table: {expected}"

    def test_session_lifecycle(self, db_session):
        assert db_session is not None
        # Simple query against the isolated in-memory test database
        result = db_session.execute(select(Service)).scalars().all()
        assert result == []  # Empty initially


class TestModelConstraints:
    def test_service_id_primary_key(self, db_session):
        from backend.app.models import Service
        svc1 = Service(id="svc-pk", name="PK Test", criticality="high")
        svc2 = Service(id="svc-pk", name="PK Dup", criticality="low")
        db_session.add(svc1)
        db_session.commit()
        db_session.add(svc2)
        with pytest.raises(IntegrityError):
            db_session.commit()

    def test_incident_fingerprint_unique_within_team(self, db_session):
        from backend.app.models import Team, User

        user = User(email="fingerprint-test@example.com", display_name="Fingerprint", password_hash="unused")
        db_session.add(user)
        db_session.flush()
        team_a = Team(name="Fingerprint A", created_by=user.id)
        team_b = Team(name="Fingerprint B", created_by=user.id)
        db_session.add_all([team_a, team_b])
        db_session.flush()
        svc = Service(id="svc-fp", name="Svc FP", criticality="high")
        db_session.add(svc)
        db_session.commit()

        inc1 = Incident(fingerprint="fp-pk", title="Inc1", source="m", service_id="svc-fp", team_id=team_a.id)
        cross_team = Incident(fingerprint="fp-pk", title="Inc2", source="m", service_id="svc-fp", team_id=team_b.id)
        same_team = Incident(fingerprint="fp-pk", title="Inc3", source="m", service_id="svc-fp", team_id=team_a.id)
        db_session.add(inc1)
        db_session.commit()
        db_session.add(cross_team)
        db_session.commit()
        db_session.add(same_team)
        with pytest.raises(IntegrityError):
            db_session.commit()

    def test_idempotency_key_unique(self, db_session):
        from backend.app.models import IdempotencyKey
        key1 = IdempotencyKey(key="idem-pk")
        key2 = IdempotencyKey(key="idem-pk")
        db_session.add(key1)
        db_session.commit()
        db_session.add(key2)
        with pytest.raises(IntegrityError):
            db_session.commit()

    def test_incident_service_foreign_key(self, db_session):
        # Incident with non-existent service_id should fail FK constraint
        # SQLite enforces FKs via the PRAGMA enabled in conftest
        inc = Incident(fingerprint="fp-fk", title="FK Test", source="m", service_id="nonexistent")
        db_session.add(inc)
        # SQLAlchemy may raise IntegrityError or OperationalError for FK violations
        from sqlalchemy.exc import IntegrityError, OperationalError
        with pytest.raises((IntegrityError, OperationalError)):
            db_session.flush()
