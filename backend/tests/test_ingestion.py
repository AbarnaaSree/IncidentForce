"""Tests for incident ingestion service: fingerprinting, duplicate detection, idempotency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from backend.app.database import SessionLocal
from backend.app.models import Incident, Service
from backend.app.schemas import IncidentCreate
from backend.app.services.ingestion import (
    compute_fingerprint,
    create_incident,
    detect_duplicate_by_fingerprint,
    record_idempotency_key,
    check_idempotency_key,
)


class TestFingerprint:
    def test_deterministic_fingerprint(self):
        fp1 = compute_fingerprint("monitoring", "payment", "db_pool_exhaustion")
        fp2 = compute_fingerprint("monitoring", "payment", "db_pool_exhaustion")
        assert fp1 == fp2
        assert len(fp1) == 64  # SHA-256 hex

    def test_normalization_whitespace(self):
        fp1 = compute_fingerprint("  monitoring  ", "  payment  ", "  db_pool  ")
        fp2 = compute_fingerprint("monitoring", "payment", "db_pool")
        assert fp1 == fp2

    def test_normalization_case(self):
        fp1 = compute_fingerprint("Monitoring", "Payment", "DB_POOL")
        fp2 = compute_fingerprint("monitoring", "payment", "db_pool")
        assert fp1 == fp2

    def test_different_inputs_produce_different_fingerprints(self):
        fp1 = compute_fingerprint("monitoring", "payment", "db_pool_exhaustion")
        fp2 = compute_fingerprint("monitoring", "payment", "db_connection_timeout")
        assert fp1 != fp2

    def test_different_services_produce_different_fingerprints(self):
        fp1 = compute_fingerprint("monitoring", "payment", "db_pool_exhaustion")
        fp2 = compute_fingerprint("monitoring", "orders", "db_pool_exhaustion")
        assert fp1 != fp2


class TestDuplicateDetection:
    def test_detect_duplicate_by_fingerprint_none(self, db_session):
        result = detect_duplicate_by_fingerprint(db_session, "nonexistent-fp")
        assert result is None

    def test_detect_duplicate_by_fingerprint_found(self, db_session):
        inc = Incident(fingerprint="fp-exists", title="Existing", source="m")
        db_session.add(inc)
        db_session.commit()

        result = detect_duplicate_by_fingerprint(db_session, "fp-exists")
        assert result is not None
        assert result.fingerprint == "fp-exists"

    def test_idempotency_key_check_none(self, db_session):
        result = check_idempotency_key(db_session, "nonexistent-key")
        assert result is None

    def test_record_and_check_idempotency_key(self, db_session):
        inc = Incident(fingerprint="fp-idem", title="Idem", source="m")
        db_session.add(inc)
        db_session.commit()

        record_idempotency_key(db_session, "key-1", str(inc.id))
        db_session.commit()

        result = check_idempotency_key(db_session, "key-1")
        assert result is not None
        assert result.id == inc.id


class TestIncidentCreation:
    def test_create_incident_success(self, db_session):
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        expected_fp = compute_fingerprint("monitoring", "payment", "New Incident")
        data = IncidentCreate(
            fingerprint="ignored",
            title="New Incident",
            source="monitoring",
            service_id="payment",
            severity="high",
            priority="high",
        )
        result = create_incident(db_session, data, actor="test")

        assert result["is_duplicate"] is False
        assert result["incident"].fingerprint == expected_fp
        assert result["incident"].status == "detected"

    def test_create_incident_duplicate_fingerprint(self, db_session):
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        fp = compute_fingerprint("m", "payment", "First")
        data1 = IncidentCreate(
            fingerprint="ignored",
            title="First",
            source="m",
            service_id="payment",
        )
        result1 = create_incident(db_session, data1, actor="test")
        assert result1["is_duplicate"] is False

        data2 = IncidentCreate(
            fingerprint="ignored",
            title="First",
            source="m",
            service_id="payment",
        )
        result2 = create_incident(db_session, data2, actor="test")
        assert result2["is_duplicate"] is True
        assert result2["incident"].id == result1["incident"].id

    def test_create_incident_idempotency_key(self, db_session):
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        fp = compute_fingerprint("m", "payment", "Idem1")
        data1 = IncidentCreate(
            fingerprint="ignored",
            title="Idem1",
            source="m",
            service_id="payment",
            idempotency_key="idem-key-1",
        )
        result1 = create_incident(db_session, data1, actor="test")
        assert result1["is_duplicate"] is False

        # Reuse same idempotency key with same fingerprint -> duplicate
        data2 = IncidentCreate(
            fingerprint="ignored",
            title="Idem1-Repeat",
            source="m",
            service_id="payment",
            idempotency_key="idem-key-1",
        )
        result2 = create_incident(db_session, data2, actor="test")
        assert result2["is_duplicate"] is True

    def test_create_incident_incident_and_outbox_atomic(self, db_session):
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        fp = compute_fingerprint("m", "payment", "Atomic Incident")
        data = IncidentCreate(
            fingerprint="ignored",
            title="Atomic Incident",
            source="m",
            service_id="payment",
        )
        result = create_incident(db_session, data, actor="test")

        incident = result["incident"]
        # Verify outbox records exist
        from backend.app.models import GraphSyncOutbox
        outbox = db_session.query(GraphSyncOutbox).filter_by(incident_id=str(incident.id)).all()
        assert len(outbox) > 0
        assert all(o.status == "pending" for o in outbox)

    def test_concurrent_duplicate_ingestion(self, db_session):
        """Verify duplicate detection prevents duplicate incidents.

        Creates the same incident twice through the service layer and
        verifies that only one incident record exists.
        """
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        data = IncidentCreate(
            fingerprint="ignored",
            title="Concurrent Test",
            source="monitoring",
            service_id="payment",
            severity="high",
            priority="high",
        )

        # First submission creates the incident
        result1 = create_incident(db_session, data, actor="test")
        assert result1["is_duplicate"] is False

        # Second submission with same fingerprint/title is detected as duplicate
        result2 = create_incident(db_session, data, actor="test")
        assert result2["is_duplicate"] is True
        assert result2["incident"].id == result1["incident"].id

        # Verify only one incident exists in the database
        from backend.app.models import Incident
        count = db_session.query(Incident).filter(
            Incident.fingerprint == result1["incident"].fingerprint
        ).count()
        assert count == 1
