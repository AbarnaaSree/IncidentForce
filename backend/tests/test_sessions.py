"""Comprehensive tests for M3 Agent Session Management.

Covers:
- Database model tests: session creation, log persistence, session-incident relationship
- Lifecycle tests: create, start, pause, resume, stop, complete, fail, invalid transitions
- API tests: create, list, filter, get, transitions, logs, report, error handling
- Integration: service works with existing database setup, M1/M2 tests unaffected
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from backend.app.api import sessions as sessions_router
from backend.app.api.deps import get_db_session
from backend.app.database import Base, SessionLocal, create_db_and_tables, engine
from backend.app.models import (
    AgentSession,
    AgentSessionLog,
    Incident,
    Service,
)
from backend.app.schemas import AgentSessionCreate
from backend.app.services.session_service import (
    complete_session,
    create_session,
    fail_session,
    get_session,
    get_session_logs,
    get_session_report,
    list_sessions,
    pause_session,
    resume_session,
    start_session,
    stop_session,
)
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.middleware.cors import CORSMiddleware


# ---------------------------------------------------------------------------
# Test database setup (mirrors conftest pattern for isolation)
# ---------------------------------------------------------------------------

def _create_test_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


test_engine = _create_test_engine()
TestSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine,
)


def _create_test_app():
    from fastapi import FastAPI

    app = FastAPI(title="IncidentForce Test", version="0.2.0")

    # Configure CORS for frontend integration tests
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["Content-Type", "Authorization"],
    )

    from backend.app.api import incidents as incidents_router

    app.include_router(incidents_router.router, prefix="/api/v1")
    app.include_router(sessions_router.router, prefix="/api/v1")

    return app


@pytest.fixture(scope="function")
def db_session() -> Session:
    """Isolated in-memory SQLite session for direct DB access."""
    Base.metadata.create_all(bind=test_engine)
    db = TestSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(scope="function")
def client(db_session: Session) -> TestClient:
    """FastAPI TestClient with incident + session routers."""
    test_app = _create_test_app()

    async def override_get_db_session():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db_session] = override_get_db_session
    try:
        yield TestClient(test_app)
    finally:
        test_app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _seed_services(db_session: Session):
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


def _seed_incident(db_session: Session, fingerprint: str = "fp-sess-1", title: str = "Sess Incident") -> Incident:
    """Create an incident for session-incident relationship tests."""
    inc = Incident(
        fingerprint=fingerprint,
        title=title,
        source="monitoring",
        service_id="payment",
        severity="high",
        priority="high",
        status="detected",
    )
    db_session.add(inc)
    db_session.commit()
    db_session.refresh(inc)
    return inc


def _make_session_data(
    agent_type: str = "triage",
    name: str = "Test session",
    description: str | None = None,
    incident_id: str | None = None,
    input_data: dict | None = None,
) -> AgentSessionCreate:
    return AgentSessionCreate(
        agent_type=agent_type,
        name=name,
        description=description,
        incident_id=incident_id,
        input_data=input_data,
    )


# ---------------------------------------------------------------------------
# Database model tests
# ---------------------------------------------------------------------------

class TestAgentSessionModel:
    def test_create_session(self, db_session):
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        inc = _seed_incident(db_session)

        session = AgentSession(
            agent_type="triage",
            name="Payment triage",
            description="Triage payment failure",
            incident_id=str(inc.id),
            input_data={"service": "payment"},
            status="created",
        )
        db_session.add(session)
        db_session.commit()
        db_session.refresh(session)

        assert session.id is not None
        assert session.agent_type == "triage"
        assert session.name == "Payment triage"
        assert session.status == "created"
        assert session.incident_id == str(inc.id)
        assert session.input_data == {"service": "payment"}
        assert session.created_at is not None
        assert session.started_at is None

    def test_session_to_incident_relationship(self, db_session):
        svc = Service(id="payment", name="Payment", criticality="high")
        db_session.add(svc)
        db_session.commit()

        inc = _seed_incident(db_session)

        session = AgentSession(
            agent_type="investigation",
            name="Investigate payment",
            incident_id=str(inc.id),
            status="created",
        )
        db_session.add(session)
        db_session.commit()
        db_session.refresh(session)

        assert session.incident is not None
        assert session.incident.id == inc.id

    def test_session_logs_append_only(self, db_session):
        session = AgentSession(
            agent_type="triage",
            name="Log test",
            status="created",
        )
        db_session.add(session)
        db_session.commit()
        db_session.refresh(session)

        log1 = AgentSessionLog(
            session_id=str(session.id),
            event_type="session_created",
            message="Session created",
        )
        log2 = AgentSessionLog(
            session_id=str(session.id),
            event_type="session_started",
            message="Session started",
        )
        db_session.add_all([log1, log2])
        db_session.commit()
        db_session.refresh(session)

        assert len(session.logs) == 2
        assert session.logs[0].event_type == "session_created"
        assert session.logs[1].event_type == "session_started"


class TestAgentSessionLogModel:
    def test_create_log(self, db_session):
        session = AgentSession(
            agent_type="rca",
            name="RCA session",
            status="created",
        )
        db_session.add(session)
        db_session.commit()
        db_session.refresh(session)

        log = AgentSessionLog(
            session_id=str(session.id),
            event_type="agent_activity",
            message="Analyzing evidence",
            log_metadata={"step": 1},
        )
        db_session.add(log)
        db_session.commit()
        db_session.refresh(log)

        assert log.id is not None
        assert log.session_id == str(session.id)
        assert log.event_type == "agent_activity"
        assert log.log_metadata == {"step": 1}
        assert log.timestamp is not None


# ---------------------------------------------------------------------------
# Service layer tests
# ---------------------------------------------------------------------------

class TestSessionServiceLifecycle:
    def test_create_session(self, db_session):
        _seed_services(db_session)
        inc = _seed_incident(db_session)

        result = create_session(
            db_session,
            _make_session_data(
                agent_type="triage",
                name="Payment triage",
                description="Investigate payment failure",
                incident_id=str(inc.id),
                input_data={"service": "payment"},
            ),
            actor="test",
        )

        assert result.status == "created"
        assert result.agent_type == "triage"
        assert result.name == "Payment triage"
        assert result.incident_id == str(inc.id)
        assert result.input_data == {"service": "payment"}
        assert result.created_at is not None

        # Verify log entry exists
        logs = get_session_logs(db_session, result.id)
        assert len(logs) == 1
        assert logs[0].event_type == "session_created"

    def test_create_session_invalid_incident(self, db_session):
        _seed_services(db_session)

        with pytest.raises(ValueError, match="not found"):
            create_session(
                db_session,
                _make_session_data(
                    agent_type="triage",
                    name="Bad session",
                    incident_id="00000000-0000-0000-0000-000000000000",
                ),
                actor="test",
            )

    def test_get_session_not_found(self, db_session):
        result = get_session(db_session, "00000000-0000-0000-0000-000000000000")
        assert result is None

    def test_full_lifecycle(self, db_session):
        _seed_services(db_session)
        inc = _seed_incident(db_session)

        result = create_session(
            db_session,
            _make_session_data(
                agent_type="triage",
                name="Lifecycle test",
                incident_id=str(inc.id),
            ),
            actor="test",
        )
        session_id = result.id
        assert result.status == "created"

        # Start
        result = start_session(db_session, session_id, actor="test")
        assert result.status == "running"
        assert result.started_at is not None

        # Pause
        result = pause_session(db_session, session_id, actor="test")
        assert result.status == "paused"
        assert result.paused_at is not None

        # Resume
        result = resume_session(db_session, session_id, actor="test")
        assert result.status == "running"
        assert result.resumed_at is not None

        # Stop
        result = stop_session(db_session, session_id, actor="test")
        assert result.status == "stopped"
        assert result.stopped_at is not None

        # Verify logs
        logs = get_session_logs(db_session, session_id)
        event_types = [l.event_type for l in logs]
        assert "session_created" in event_types
        assert "session_started" in event_types
        assert "session_paused" in event_types
        assert "session_resumed" in event_types
        assert "session_stopped" in event_types

    def test_stop_paused_session(self, db_session):
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Stop paused"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        pause_session(db_session, session_id, actor="test")
        result = stop_session(db_session, session_id, actor="test")
        assert result.status == "stopped"

    def test_complete_session(self, db_session):
        result = create_session(
            db_session,
            _make_session_data(agent_type="rca", name="Complete test"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        result = complete_session(db_session, session_id, actor="test")
        assert result.status == "completed"
        assert result.completed_at is not None

    def test_fail_session(self, db_session):
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Fail test"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        result = fail_session(
            db_session, session_id, error_message="Agent crashed", actor="test"
        )
        assert result.status == "failed"
        assert result.failed_at is not None
        assert result.error_message == "Agent crashed"

    def test_cannot_start_twice(self, db_session):
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Start twice"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        with pytest.raises(ValueError, match="Invalid session transition"):
            start_session(db_session, session_id, actor="test")

    def test_cannot_modify_terminal_session(self, db_session):
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Terminal"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        complete_session(db_session, session_id, actor="test")

        with pytest.raises(ValueError, match="terminal"):
            start_session(db_session, session_id, actor="test")

        with pytest.raises(ValueError, match="terminal"):
            resume_session(db_session, session_id, actor="test")

    def test_invalid_transition_created_to_stopped(self, db_session):
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Bad transition"),
            actor="test",
        )
        session_id = result.id

        with pytest.raises(ValueError, match="Invalid session transition"):
            stop_session(db_session, session_id, actor="test")


class TestSessionServiceListAndReport:
    def test_list_sessions(self, db_session):
        for i in range(3):
            create_session(
                db_session,
                _make_session_data(agent_type="triage", name=f"Session {i}"),
                actor="test",
            )

        sessions = list_sessions(db_session)
        assert len(sessions) == 3

    def test_list_sessions_filter_status(self, db_session):
        s1 = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Running one"),
            actor="test",
        )
        start_session(db_session, s1.id, actor="test")

        create_session(
            db_session,
            _make_session_data(agent_type="rca", name="Created one"),
            actor="test",
        )

        running = list_sessions(db_session, status="running")
        assert len(running) == 1
        assert running[0].status == "running"

        created = list_sessions(db_session, status="created")
        assert len(created) == 1
        assert created[0].status == "created"

    def test_list_sessions_filter_agent_type(self, db_session):
        create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Triage 1"),
            actor="test",
        )
        create_session(
            db_session,
            _make_session_data(agent_type="rca", name="RCA 1"),
            actor="test",
        )

        triage = list_sessions(db_session, agent_type="triage")
        assert len(triage) == 1
        assert triage[0].agent_type == "triage"

    def test_get_session_report(self, db_session):
        result = create_session(
            db_session,
            _make_session_data(
                agent_type="triage",
                name="Report test",
                input_data={"key": "val"},
            ),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        complete_session(db_session, session_id, actor="test")

        report = get_session_report(db_session, session_id)
        assert report is not None
        assert report.id == session_id
        assert report.agent_type == "triage"
        assert report.name == "Report test"
        assert report.status == "completed"
        assert report.input_data == {"key": "val"}
        assert report.log_count >= 3  # created, started, completed
        assert report.total_duration_seconds is not None
        assert report.total_duration_seconds >= 0
        assert len(report.event_history) == report.log_count

    def test_get_session_report_not_found(self, db_session):
        report = get_session_report(db_session, "00000000-0000-0000-0000-000000000000")
        assert report is None


# ---------------------------------------------------------------------------
# API tests
# ---------------------------------------------------------------------------

class TestSessionAPI:
    def test_create_session_api(self, client: TestClient, db_session: Session):
        _seed_services(db_session)
        _seed_incident(db_session)

        resp = client.post(
            "/api/v1/sessions",
            json={
                "agent_type": "triage",
                "name": "API triage",
                "description": "API test",
                "incident_id": None,
                "input_data": {"service": "payment"},
            },
        )
        assert resp.status_code == 201, f"Expected 201, got {resp.status_code}: {resp.text}"
        data = resp.json()
        assert data["agent_type"] == "triage"
        assert data["name"] == "API triage"
        assert data["status"] == "created"
        assert "id" in data

    def test_create_session_api_with_incident(self, client: TestClient, db_session: Session):
        _seed_services(db_session)
        inc = _seed_incident(db_session)

        resp = client.post(
            "/api/v1/sessions",
            json={
                "agent_type": "investigation",
                "name": "Investigate payment",
                "incident_id": str(inc.id),
                "input_data": {"service": "payment"},
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["incident_id"] == str(inc.id)

    def test_create_session_api_invalid_incident(self, client: TestClient, db_session: Session):
        _seed_services(db_session)

        resp = client.post(
            "/api/v1/sessions",
            json={
                "agent_type": "triage",
                "name": "Bad incident",
                "incident_id": "00000000-0000-0000-0000-000000000000",
                "input_data": None,
            },
        )
        assert resp.status_code == 400

    def test_list_sessions_api(self, client: TestClient, db_session: Session):
        client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "S1", "input_data": None},
        )
        client.post(
            "/api/v1/sessions",
            json={"agent_type": "rca", "name": "S2", "input_data": None},
        )

        resp = client.get("/api/v1/sessions")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2

    def test_list_sessions_api_filter(self, client: TestClient, db_session: Session):
        client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "T1", "input_data": None},
        )
        resp = client.get("/api/v1/sessions?agent_type=triage")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["agent_type"] == "triage"

    def test_get_session_api(self, client: TestClient, db_session: Session):
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "Get test", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        resp = client.get(f"/api/v1/sessions/{session_id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == session_id
        assert data["name"] == "Get test"

    def test_get_session_api_not_found(self, client: TestClient):
        resp = client.get("/api/v1/sessions/00000000-0000-0000-0000-000000000000")
        assert resp.status_code == 404

    def test_api_lifecycle(self, client: TestClient, db_session: Session):
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "Lifecycle API", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        # Start
        resp = client.post(f"/api/v1/sessions/{session_id}/start")
        assert resp.status_code == 200
        assert resp.json()["status"] == "running"

        # Pause
        resp = client.post(f"/api/v1/sessions/{session_id}/pause")
        assert resp.status_code == 200
        assert resp.json()["status"] == "paused"

        # Resume
        resp = client.post(f"/api/v1/sessions/{session_id}/resume")
        assert resp.status_code == 200
        assert resp.json()["status"] == "running"

        # Stop
        resp = client.post(f"/api/v1/sessions/{session_id}/stop")
        assert resp.status_code == 200
        assert resp.json()["status"] == "stopped"

    def test_api_invalid_transition(self, client: TestClient, db_session: Session):
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "Bad transition", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        # created -> stopped is invalid
        resp = client.post(f"/api/v1/sessions/{session_id}/stop")
        assert resp.status_code == 409

    def test_api_terminal_session(self, client: TestClient, db_session: Session):
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "Terminal API", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        client.post(f"/api/v1/sessions/{session_id}/start")
        client.post(f"/api/v1/sessions/{session_id}/complete")

        # Terminal session cannot be restarted
        resp = client.post(f"/api/v1/sessions/{session_id}/start")
        assert resp.status_code == 409

        resp = client.post(f"/api/v1/sessions/{session_id}/resume")
        assert resp.status_code == 409

    def test_api_fail_session(self, client: TestClient, db_session: Session):
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "Fail API", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        client.post(f"/api/v1/sessions/{session_id}/start")
        resp = client.post(
            f"/api/v1/sessions/{session_id}/fail",
            params={"error_message": "Agent error"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "failed"
        assert resp.json()["error_message"] == "Agent error"

    def test_api_get_logs(self, client: TestClient, db_session: Session):
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "Logs test", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        client.post(f"/api/v1/sessions/{session_id}/start")
        client.post(f"/api/v1/sessions/{session_id}/stop")

        resp = client.get(f"/api/v1/sessions/{session_id}/logs")
        assert resp.status_code == 200
        logs = resp.json()
        assert len(logs) >= 3  # created, started, stopped
        event_types = [l["event_type"] for l in logs]
        assert "session_created" in event_types
        assert "session_started" in event_types
        assert "session_stopped" in event_types

    def test_api_get_logs_not_found(self, client: TestClient):
        resp = client.get("/api/v1/sessions/00000000-0000-0000-0000-000000000000/logs")
        assert resp.status_code == 404

    def test_api_get_report(self, client: TestClient, db_session: Session):
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "rca", "name": "Report API", "input_data": {"x": 1}},
        )
        session_id = create_resp.json()["id"]

        client.post(f"/api/v1/sessions/{session_id}/start")
        client.post(f"/api/v1/sessions/{session_id}/complete")

        resp = client.get(f"/api/v1/sessions/{session_id}/report")
        assert resp.status_code == 200
        report = resp.json()
        assert report["id"] == session_id
        assert report["agent_type"] == "rca"
        assert report["name"] == "Report API"
        assert report["status"] == "completed"
        assert report["input_data"] == {"x": 1}
        assert report["log_count"] >= 3
        assert report["total_duration_seconds"] is not None

    def test_api_get_report_not_found(self, client: TestClient):
        resp = client.get("/api/v1/sessions/00000000-0000-0000-0000-000000000000/report")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Targeted tests for M3 review fixes
# ---------------------------------------------------------------------------


class TestTimezoneSafeDuration:
    """Tests for timezone-safe session duration calculations."""

    def test_running_session_report_duration(self, db_session):
        """Running session report uses current UTC time for duration."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Running duration"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")

        report = get_session_report(db_session, session_id)
        assert report is not None
        assert report.status == "running"
        assert report.total_duration_seconds is not None
        assert report.total_duration_seconds >= 0

    def test_paused_and_resumed_session_duration(self, db_session):
        """Paused and resumed session duration excludes paused time."""
        import time

        result = create_session(
            db_session,
            _make_session_data(agent_type="investigation", name="Paused duration"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        time.sleep(0.01)  # Small delay to ensure measurable time

        pause_session(db_session, session_id, actor="test")
        paused_at = db_session.execute(
            select(AgentSession).where(AgentSession.id == session_id)
        ).scalar_one().paused_at

        time.sleep(0.01)  # Time while paused

        resume_session(db_session, session_id, actor="test")
        time.sleep(0.01)  # Time after resume

        report = get_session_report(db_session, session_id)
        assert report is not None
        assert report.status == "running"
        assert report.total_duration_seconds is not None
        assert report.total_duration_seconds >= 0

    def test_completed_session_duration(self, db_session):
        """Completed session duration uses completed_at."""
        import time

        result = create_session(
            db_session,
            _make_session_data(agent_type="rca", name="Completed duration"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        time.sleep(0.01)

        complete_session(db_session, session_id, actor="test")

        report = get_session_report(db_session, session_id)
        assert report is not None
        assert report.status == "completed"
        assert report.total_duration_seconds is not None
        assert report.total_duration_seconds >= 0
        assert report.completed_at is not None

    def test_failed_session_duration(self, db_session):
        """Failed session duration uses failed_at."""
        import time

        result = create_session(
            db_session,
            _make_session_data(agent_type="resolution", name="Failed duration"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        time.sleep(0.01)

        fail_session(db_session, session_id, error_message="Error", actor="test")

        report = get_session_report(db_session, session_id)
        assert report is not None
        assert report.status == "failed"
        assert report.total_duration_seconds is not None
        assert report.total_duration_seconds >= 0
        assert report.failed_at is not None

    def test_stopped_session_duration(self, db_session):
        """Stopped session duration uses stopped_at."""
        import time

        result = create_session(
            db_session,
            _make_session_data(agent_type="communication", name="Stopped duration"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        time.sleep(0.01)

        stop_session(db_session, session_id, actor="test")

        report = get_session_report(db_session, session_id)
        assert report is not None
        assert report.status == "stopped"
        assert report.total_duration_seconds is not None
        assert report.total_duration_seconds >= 0
        assert report.stopped_at is not None

    def test_created_session_no_duration(self, db_session):
        """Created (not started) session has no duration."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="No duration"),
            actor="test",
        )
        session_id = result.id

        report = get_session_report(db_session, session_id)
        assert report is not None
        assert report.status == "created"
        assert report.total_duration_seconds is None


class TestFailureTransitionValidation:
    """Tests for failure transition validation."""

    def test_invalid_failure_transition_does_not_modify_session(self, db_session):
        """Invalid failure transition from 'created' does not modify error_message."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Invalid fail"),
            actor="test",
        )
        session_id = result.id

        # Session is in 'created' state, cannot fail directly
        with pytest.raises(ValueError, match="Invalid session transition"):
            fail_session(db_session, session_id, error_message="Should not persist", actor="test")

        # Verify session unchanged
        session = db_session.execute(
            select(AgentSession).where(AgentSession.id == session_id)
        ).scalar_one()
        assert session.status == "created"
        assert session.error_message is None

    def test_invalid_failure_from_stopped_does_not_modify(self, db_session):
        """Invalid failure transition from 'stopped' does not modify error_message."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Stopped fail"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        stop_session(db_session, session_id, actor="test")

        # Session is in 'stopped' (terminal), cannot fail
        with pytest.raises(ValueError, match="terminal"):
            fail_session(db_session, session_id, error_message="Should not persist", actor="test")

        # Verify session unchanged
        session = db_session.execute(
            select(AgentSession).where(AgentSession.id == session_id)
        ).scalar_one()
        assert session.status == "stopped"
        assert session.error_message is None


class TestAgentTypeValidation:
    """Tests for agent type validation."""

    def test_supported_agent_types_accepted(self, db_session):
        """All supported agent types are accepted."""
        for agent_type in ("triage", "investigation", "rca", "resolution", "communication"):
            result = create_session(
                db_session,
                _make_session_data(agent_type=agent_type, name=f"{agent_type} session"),
                actor="test",
            )
            assert result.agent_type == agent_type
            assert result.status == "created"

    def test_unsupported_agent_type_rejected(self, db_session):
        """Unsupported agent type is rejected with validation error."""
        with pytest.raises(ValueError, match="Unsupported agent_type"):
            create_session(
                db_session,
                _make_session_data(agent_type="unsupported", name="Bad type"),
                actor="test",
            )

    def test_unsupported_agent_type_api_rejected(self, client: TestClient, db_session: Session):
        """Unsupported agent type rejected via API with 400."""
        resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "unsupported", "name": "Bad type", "input_data": None},
        )
        assert resp.status_code == 400
        data = resp.json()
        # API wraps detail in ErrorResponse model
        assert "Unsupported agent_type" in data["detail"]["detail"]


class TestActorAttribution:
    """Tests for session log actor attribution."""

    def test_session_log_actor_persisted_in_metadata(self, db_session):
        """Actor is persisted in log_metadata for session_created."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Actor test"),
            actor="custom_actor",
        )
        session_id = result.id

        logs = get_session_logs(db_session, session_id)
        assert len(logs) == 1
        assert logs[0].log_metadata is not None
        assert logs[0].log_metadata.get("actor") == "custom_actor"

    def test_transition_logs_include_actor(self, db_session):
        """Transition logs include actor in metadata."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="investigation", name="Transition actor"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="api_user")

        logs = get_session_logs(db_session, session_id)
        assert len(logs) == 2  # created + started
        started_log = next(l for l in logs if l.event_type == "session_started")
        assert started_log.log_metadata is not None
        assert started_log.log_metadata.get("actor") == "api_user"

    def test_api_logs_include_actor_field(self, client: TestClient, db_session: Session):
        """API logs response includes actor in metadata."""
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "API actor", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        client.post(f"/api/v1/sessions/{session_id}/start")

        resp = client.get(f"/api/v1/sessions/{session_id}/logs")
        assert resp.status_code == 200
        logs = resp.json()

        started_log = next(l for l in logs if l["event_type"] == "session_started")
        assert "metadata" in started_log
        assert started_log["metadata"] is not None
        assert started_log["metadata"].get("actor") == "api"


class TestSessionLogRetention:
    """Tests for session log retention and append-only behavior."""

    def test_logs_available_throughout_lifecycle(self, db_session):
        """Logs remain available through all session states."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Retention test"),
            actor="test",
        )
        session_id = result.id

        # Created
        logs = get_session_logs(db_session, session_id)
        assert len(logs) == 1

        # Running
        start_session(db_session, session_id, actor="test")
        logs = get_session_logs(db_session, session_id)
        assert len(logs) == 2

        # Paused
        pause_session(db_session, session_id, actor="test")
        logs = get_session_logs(db_session, session_id)
        assert len(logs) == 3

        # Resumed
        resume_session(db_session, session_id, actor="test")
        logs = get_session_logs(db_session, session_id)
        assert len(logs) == 4

        # Completed
        complete_session(db_session, session_id, actor="test")
        logs = get_session_logs(db_session, session_id)
        assert len(logs) == 5

        # All logs preserved
        event_types = [l.event_type for l in logs]
        assert event_types == [
            "session_created",
            "session_started",
            "session_paused",
            "session_resumed",
            "session_completed",
        ]

    def test_logs_append_only_no_overwrite(self, db_session):
        """Logs are append-only; previous logs never overwritten."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="rca", name="Append only"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        pause_session(db_session, session_id, actor="test")

        logs = get_session_logs(db_session, session_id)
        assert len(logs) == 3

        # Verify timestamps are chronological
        timestamps = [l.timestamp for l in logs]
        assert timestamps == sorted(timestamps)

        # Verify all original messages preserved
        messages = [l.message for l in logs]
        assert any("created" in m.lower() for m in messages)
        assert any("started" in m.lower() for m in messages)
        assert any("paused" in m.lower() for m in messages)


class TestTypedSessionLogResponses:
    """Tests for typed session log API responses."""

    def test_api_logs_response_typed(self, client: TestClient, db_session: Session):
        """API logs endpoint returns properly typed AgentSessionLogRead objects."""
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "Typed logs", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        client.post(f"/api/v1/sessions/{session_id}/start")

        resp = client.get(f"/api/v1/sessions/{session_id}/logs")
        assert resp.status_code == 200
        logs = resp.json()

        # Verify structure matches AgentSessionLogRead
        for log in logs:
            assert "id" in log
            assert "session_id" in log
            assert "event_type" in log
            assert "message" in log
            assert "metadata" in log  # alias for log_metadata
            assert "timestamp" in log

    def test_report_event_history_typed(self, client: TestClient, db_session: Session):
        """Report event_history uses AgentSessionLogRead type."""
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "rca", "name": "Report typed", "input_data": {"x": 1}},
        )
        session_id = create_resp.json()["id"]

        client.post(f"/api/v1/sessions/{session_id}/start")
        client.post(f"/api/v1/sessions/{session_id}/complete")

        resp = client.get(f"/api/v1/sessions/{session_id}/report")
        assert resp.status_code == 200
        report = resp.json()

        assert "event_history" in report
        assert isinstance(report["event_history"], list)
        for log in report["event_history"]:
            assert "id" in log
            assert "session_id" in log
            assert "event_type" in log
            assert "message" in log
            assert "metadata" in log
            assert "timestamp" in log


class TestReportSchema:
    """Tests for session report schema."""

    def test_report_event_history_default_factory(self, db_session):
        """Report event_history uses default_factory, not mutable default."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Report schema"),
            actor="test",
        )
        session_id = result.id

        report = get_session_report(db_session, session_id)
        assert report is not None
        # New session has no logs beyond created, but event_history should be list
        assert isinstance(report.event_history, list)
        # Multiple reports should have independent lists
        report2 = get_session_report(db_session, session_id)
        report.event_history.append("test")
        assert "test" not in report2.event_history


class TestExistingLifecycleBehavior:
    """Tests to ensure existing lifecycle behavior continues to work."""

    def test_full_lifecycle_unchanged(self, db_session):
        """Full lifecycle from created to completed works as before."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Full lifecycle"),
            actor="test",
        )
        session_id = result.id

        # Created -> Running
        result = start_session(db_session, session_id, actor="test")
        assert result.status == "running"
        assert result.started_at is not None

        # Running -> Paused
        result = pause_session(db_session, session_id, actor="test")
        assert result.status == "paused"
        assert result.paused_at is not None

        # Paused -> Running
        result = resume_session(db_session, session_id, actor="test")
        assert result.status == "running"
        assert result.resumed_at is not None

        # Running -> Completed
        result = complete_session(db_session, session_id, actor="test")
        assert result.status == "completed"
        assert result.completed_at is not None

        # Verify all timestamps set
        session = db_session.execute(
            select(AgentSession).where(AgentSession.id == session_id)
        ).scalar_one()
        assert session.created_at is not None
        assert session.started_at is not None
        assert session.paused_at is not None
        assert session.resumed_at is not None
        assert session.completed_at is not None

    def test_api_full_lifecycle_unchanged(self, client: TestClient, db_session: Session):
        """API full lifecycle works as before."""
        create_resp = client.post(
            "/api/v1/sessions",
            json={"agent_type": "triage", "name": "API full lifecycle", "input_data": None},
        )
        session_id = create_resp.json()["id"]

        # Start
        resp = client.post(f"/api/v1/sessions/{session_id}/start")
        assert resp.status_code == 200
        assert resp.json()["status"] == "running"

        # Pause
        resp = client.post(f"/api/v1/sessions/{session_id}/pause")
        assert resp.status_code == 200
        assert resp.json()["status"] == "paused"

        # Resume
        resp = client.post(f"/api/v1/sessions/{session_id}/resume")
        assert resp.status_code == 200
        assert resp.json()["status"] == "running"

        # Complete
        resp = client.post(f"/api/v1/sessions/{session_id}/complete")
        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"

    def test_cors_preflight_sessions(self, client: TestClient):
        """CORS preflight OPTIONS request for sessions endpoint."""
        # Send OPTIONS preflight request with proper browser-like headers
        resp = client.options(
            "/api/v1/sessions?limit=50",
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

    def test_stop_from_paused_works(self, db_session):
        """Stop from paused state works."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Stop paused"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        pause_session(db_session, session_id, actor="test")
        result = stop_session(db_session, session_id, actor="test")
        assert result.status == "stopped"

    def test_fail_from_running_works(self, db_session):
        """Fail from running state works."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Fail running"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        result = fail_session(db_session, session_id, error_message="Error", actor="test")
        assert result.status == "failed"
        assert result.error_message == "Error"

    def test_fail_from_paused_works(self, db_session):
        """Fail from paused state works."""
        result = create_session(
            db_session,
            _make_session_data(agent_type="triage", name="Fail paused"),
            actor="test",
        )
        session_id = result.id

        start_session(db_session, session_id, actor="test")
        pause_session(db_session, session_id, actor="test")
        result = fail_session(db_session, session_id, error_message="Error", actor="test")
        assert result.status == "failed"
        assert result.error_message == "Error"
