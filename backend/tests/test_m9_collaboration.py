"""M9 authentication and governance integration tests using isolated SQLite."""
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.auth import router as auth_router, current_user, require_operational_write
from backend.app.api.deps import get_db_session
from backend.app.api.governance import router as governance_router
from backend.app.api.incidents import router as incidents_router
from backend.app.api.sessions import router as sessions_router
from backend.app.database import Base
from backend.app.models import AuditEvent, Incident, Notification, Team, TeamMembership, User
from backend.app.services.auth import issue_token


def _client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(governance_router)
    app.include_router(incidents_router, prefix="/api/v1", dependencies=[Depends(current_user), Depends(require_operational_write)])
    app.include_router(sessions_router, prefix="/api/v1", dependencies=[Depends(current_user), Depends(require_operational_write)])

    def db_override():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db_session] = db_override
    return TestClient(app), factory, engine


def test_bootstrap_invitation_roles_approvals_notifications_and_audit(monkeypatch):
    monkeypatch.setenv("INCIDENTFORCE_SECRET_KEY", "unit-test-secret-key-with-at-least-32-characters")
    client, factory, engine = _client()
    try:
        assert client.get("/api/v1/auth/me").status_code == 401
        owner_response = client.post("/api/v1/auth/register", json={"email": "owner@example.com", "display_name": "Owner", "password": "a-long-test-password"})
        assert owner_response.status_code == 201
        owner = owner_response.json()
        owner_headers = {"Authorization": f"Bearer {owner['access_token']}", "X-IncidentForce-Team": owner["team_id"]}
        with factory() as db:
            stored = db.query(User).filter_by(email="owner@example.com").one()
            assert stored.password_hash != "a-long-test-password"
            assert stored.password_hash.startswith("$2b$")
        import jwt
        expired = jwt.encode({"sub": owner["user"]["id"], "jti": "expired-jti", "exp": int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp())}, "unit-test-secret-key-with-at-least-32-characters", algorithm="HS256")
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

        invite_response = client.post(f"/api/v1/teams/{owner['team_id']}/invitations", headers=owner_headers, json={"email": "reviewer@example.com", "role": "admin"})
        assert invite_response.status_code == 201
        invite_token = invite_response.json()["invitation_token"]
        accept = client.post("/api/v1/auth/accept-invitation", json={"token": invite_token, "display_name": "Reviewer", "password": "another-long-password"})
        assert accept.status_code == 201
        assert client.post("/api/v1/auth/accept-invitation", json={"token": invite_token, "display_name": "Reviewer", "password": "another-long-password"}).status_code == 400
        reviewer_login = client.post("/api/v1/auth/login", json={"email": "reviewer@example.com", "password": "another-long-password"})
        assert reviewer_login.status_code == 200
        reviewer_headers = {"Authorization": f"Bearer {reviewer_login.json()['access_token']}", "X-IncidentForce-Team": owner["team_id"]}

        viewer_invite = client.post(f"/api/v1/teams/{owner['team_id']}/invitations", headers=owner_headers, json={"email": "viewer@example.com", "role": "viewer"}).json()
        assert client.post("/api/v1/auth/accept-invitation", json={"token": viewer_invite["invitation_token"], "display_name": "Viewer", "password": "viewer-long-password"}).status_code == 201
        viewer_login = client.post("/api/v1/auth/login", json={"email": "viewer@example.com", "password": "viewer-long-password"}).json()
        viewer_headers = {"Authorization": f"Bearer {viewer_login['access_token']}", "X-IncidentForce-Team": owner["team_id"]}


        other_team = client.post("/api/v1/teams", headers=reviewer_headers, json={"name": "Reviewer private team"}).json()
        assert client.get(f"/api/v1/teams/{other_team['id']}", headers=owner_headers).status_code == 403
        with factory() as db:
            db.add_all([
                Incident(fingerprint="scope-team-a", title="Team A incident", source="test", team_id=owner["team_id"]),
                Incident(fingerprint="scope-team-b", title="Team B incident", source="test", team_id=other_team["id"]),
            ])
            db.commit()
        team_a_incidents = client.get("/api/v1/incidents", headers=owner_headers)
        assert team_a_incidents.status_code == 200
        assert [row["title"] for row in team_a_incidents.json()] == ["Team A incident"]
        incident_id = team_a_incidents.json()[0]["id"]
        assert client.get("/api/v1/incidents", headers=viewer_headers).status_code == 200
        assert client.patch(f"/api/v1/incidents/{incident_id}/status", headers=viewer_headers, json={"status": "investigating"}).status_code == 403
        session_response = client.post("/api/v1/sessions", headers=reviewer_headers, json={"agent_type": "investigation", "name": "Shared incident investigation", "incident_id": incident_id})
        assert session_response.status_code == 201
        session_id = session_response.json()["id"]
        assert client.post("/api/v1/sessions", headers=viewer_headers, json={"agent_type": "investigation", "name": "Viewer write attempt"}).status_code == 403
        team_a_sessions = client.get("/api/v1/sessions", headers=owner_headers)
        assert [row["id"] for row in team_a_sessions.json()] == [session_id]
        assert client.post(f"/api/v1/sessions/{session_id}/start", headers=reviewer_headers).status_code == 200
        assert client.post(f"/api/v1/sessions/{session_id}/complete", headers=reviewer_headers).status_code == 200

        team_b_headers = {"Authorization": reviewer_headers["Authorization"], "X-IncidentForce-Team": other_team["id"]}
        session_b = client.post("/api/v1/sessions", headers=team_b_headers, json={"agent_type": "investigation", "name": "Private team session"})
        assert session_b.status_code == 201
        assert client.get("/api/v1/sessions", headers=owner_headers).json()[0]["id"] == session_id

        bad_login = client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "incorrect"})
        assert bad_login.status_code == 401
        unknown_login = client.post("/api/v1/auth/login", json={"email": "missing@example.com", "password": "incorrect"})
        assert unknown_login.status_code == 401 and unknown_login.json() == bad_login.json()
        request = client.post(f"/api/v1/teams/{owner['team_id']}/approvals", headers=owner_headers, json={"action": "restart_service", "resource_type": "incident", "resource_id": incident_id, "reason": "Restore capacity"})
        assert request.status_code == 201, request.text
        approval_id = request.json()["id"]
        assert client.post(f"/api/v1/teams/{owner['team_id']}/members", headers=owner_headers, json={"email": "reviewer@example.com", "role": "admin"}).status_code == 409
        self_review = client.post(f"/api/v1/teams/{owner['team_id']}/approvals/{approval_id}/decision", headers=owner_headers, json={"decision": "approved"})
        assert self_review.status_code == 403
        decision = client.post(f"/api/v1/teams/{owner['team_id']}/approvals/{approval_id}/decision", headers=reviewer_headers, json={"decision": "approved", "comments": "Reviewed"})
        assert decision.status_code == 200
        assert decision.json()["status"] == "approved"
        assert "execution" not in decision.json()
        assert client.post(f"/api/v1/teams/{owner['team_id']}/approvals/{approval_id}/decision", headers=reviewer_headers, json={"decision": "rejected"}).status_code == 409

        expired_request = client.post(f"/api/v1/teams/{owner['team_id']}/approvals", headers=owner_headers, json={"action": "scale", "resource_type": "incident", "resource_id": incident_id, "reason": "Capacity review"}).json()
        with factory() as db:
            from backend.app.models import ApprovalRequest
            expired_row = db.get(ApprovalRequest, expired_request["id"])
            expired_row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
            db.commit()
        assert client.get(f"/api/v1/teams/{owner['team_id']}/approvals?status=expired", headers=owner_headers).json()[0]["id"] == expired_request["id"]
        assert client.post(f"/api/v1/teams/{owner['team_id']}/approvals/{expired_request['id']}/decision", headers=reviewer_headers, json={"decision": "approved"}).status_code == 409

        audit_response = client.get(f"/api/v1/teams/{owner['team_id']}/audit", headers=reviewer_headers)
        assert audit_response.status_code == 200
        audit_text = audit_response.text
        assert owner["access_token"] not in audit_text and "a-long-test-password" not in audit_text
        assert client.get("/api/v1/notifications", headers=reviewer_headers).status_code == 200
        assert client.get(f"/api/v1/teams/{owner['team_id']}/reports/operations", headers=viewer_headers).status_code == 200
        csv_report = client.get(f"/api/v1/teams/{owner['team_id']}/reports/operations?export=csv", headers=owner_headers)
        assert csv_report.status_code == 200 and csv_report.headers["content-type"].startswith("text/csv")
        report = client.get(f"/api/v1/teams/{owner['team_id']}/reports/operations", headers=owner_headers).json()
        assert report["incidents"]["total"] == 1
        notifications = client.get("/api/v1/notifications?unread_only=true", headers=reviewer_headers).json()
        assert notifications
        assert client.post(f"/api/v1/notifications/{notifications[0]['id']}/read", headers=reviewer_headers).status_code == 204
        assert client.post(f"/api/v1/notifications/{notifications[0]['id']}/read", headers=owner_headers).status_code == 404
        with factory() as db:
            assert db.query(TeamMembership).count() == 4
            assert db.query(AuditEvent).count() >= 5
            assert db.query(Notification).count() >= 2

        # Repeating a role transition is successful and does not duplicate its
        # audit event or notification; the second request is a no-op.
        role_url = f"/api/v1/teams/{owner['team_id']}/members/{reviewer_login.json()['user']['id']}"
        assert client.patch(role_url, headers=owner_headers, json={"role": "operator"}).status_code == 200
        with factory() as db:
            notifications_before_retry = db.query(Notification).filter_by(team_id=owner["team_id"], kind="team_role_changed").count()
        assert client.patch(role_url, headers=owner_headers, json={"role": "operator"}).status_code == 200
        with factory() as db:
            assert db.query(AuditEvent).filter_by(action="team.role_changed", resource_id=reviewer_login.json()["user"]["id"]).count() == 1
            assert db.query(Notification).filter_by(team_id=owner["team_id"], kind="team_role_changed").count() == notifications_before_retry
        assert client.post("/api/v1/auth/logout", headers=owner_headers).status_code == 204
        assert client.get("/api/v1/auth/me", headers=owner_headers).status_code == 401
    finally:
        client.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_alembic_upgrade_preserves_legacy_operational_rows(tmp_path):
    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "legacy.db"
    url = f"sqlite:///{db_path.as_posix()}"
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE services (id VARCHAR PRIMARY KEY, name VARCHAR NOT NULL, description TEXT, owner_team VARCHAR, criticality VARCHAR NOT NULL DEFAULT 'medium', status VARCHAR NOT NULL DEFAULT 'active', created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL)")
        conn.exec_driver_sql("CREATE TABLE incidents (id VARCHAR PRIMARY KEY, fingerprint VARCHAR NOT NULL UNIQUE, title VARCHAR NOT NULL, description TEXT, source VARCHAR NOT NULL, service_id VARCHAR REFERENCES services(id), severity VARCHAR NOT NULL DEFAULT 'medium', priority VARCHAR NOT NULL DEFAULT 'medium', status VARCHAR NOT NULL DEFAULT 'detected', detected_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, resolved_at DATETIME, created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL)")
        conn.exec_driver_sql("INSERT INTO incidents (id, fingerprint, title, source, severity, priority, status) VALUES ('legacy-incident', 'legacy-fp', 'Legacy row', 'test', 'high', 'high', 'detected')")
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
    with engine.connect() as conn:
        row = conn.exec_driver_sql("SELECT id, title, team_id FROM incidents WHERE id='legacy-incident'").one()
        assert row._mapping["title"] == "Legacy row"
        assert row._mapping["team_id"] is None
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "m9_tenant_dedupe"
    # Re-running upgrade against the current head is safe and leaves legacy
    # operational records untouched.
    command.upgrade(config, "head")
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT title FROM incidents WHERE id='legacy-incident'").scalar_one() == "Legacy row"
    engine.dispose()


def test_alembic_fresh_database_and_repeated_upgrade(tmp_path):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    db_path = tmp_path / "fresh.db"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        inspector = inspect(engine)
        assert {"users", "teams", "incidents", "team_idempotency_keys"} <= set(inspector.get_table_names())
        with engine.connect() as conn:
            assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one() == "m9_tenant_dedupe"
    finally:
        engine.dispose()


def test_removed_team_notifications_are_inaccessible_but_remaining_team_works(monkeypatch):
    monkeypatch.setenv("INCIDENTFORCE_SECRET_KEY", "unit-test-secret-key-with-at-least-32-characters")
    client, factory, engine = _client()
    try:
        with factory() as db:
            user = User(email="multi@example.com", display_name="Multi", password_hash="unused")
            db.add(user)
            db.flush()
            team_a = Team(name="Team A", created_by=user.id)
            team_b = Team(name="Team B", created_by=user.id)
            db.add_all([team_a, team_b])
            db.flush()
            db.add_all([
                TeamMembership(team_id=team_a.id, user_id=user.id, role="admin"),
                TeamMembership(team_id=team_b.id, user_id=user.id, role="admin"),
                Notification(user_id=user.id, team_id=team_a.id, kind="test", title="A", body="A", dedupe_key="a"),
                Notification(user_id=user.id, team_id=team_b.id, kind="test", title="B", body="B", dedupe_key="b"),
                Notification(user_id=user.id, team_id=None, kind="test", title="Personal", body="P", dedupe_key="p"),
            ])
            db.commit()
            user_id, team_a_id, team_b_id = user.id, team_a.id, team_b.id
            team_b_notice_id = db.query(Notification).filter_by(team_id=team_b_id).one().id
        token, _, _ = issue_token(user_id)
        headers = {"Authorization": f"Bearer {token}"}
        with factory() as db:
            db.query(TeamMembership).filter_by(user_id=user_id, team_id=team_b_id).delete()
            db.commit()

        listed = client.get("/api/v1/notifications", headers=headers)
        assert listed.status_code == 200
        assert {row["team_id"] for row in listed.json()} == {None, team_a_id}
        denied = client.post(f"/api/v1/notifications/{team_b_notice_id}/read", headers=headers)
        assert denied.status_code == 404
        assert denied.json() == {"detail": "Notification not found"}
        assert client.post("/api/v1/notifications/read-all", headers=headers).status_code == 204
        with factory() as db:
            assert db.get(Notification, team_b_notice_id).is_read is False
            assert db.query(Notification).filter_by(team_id=team_a_id, is_read=True).count() == 1
            assert db.query(Notification).filter_by(team_id=None, is_read=True).count() == 1
        # Remaining-team notifications are still individually accessible.
        team_a_notice_id = next(row["id"] for row in listed.json() if row["team_id"] == team_a_id)
        assert client.post(f"/api/v1/notifications/{team_a_notice_id}/read", headers=headers).status_code == 204
    finally:
        client.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_incident_fingerprints_and_idempotency_keys_are_team_scoped():
    from backend.app.schemas import IncidentCreate
    from backend.app.services.ingestion import create_incident

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE team_idempotency_keys (team_id VARCHAR NOT NULL, key VARCHAR NOT NULL, incident_id VARCHAR NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (team_id, key))")
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        with factory() as db:
            user = User(email="ingest@example.com", display_name="Ingest", password_hash="unused")
            db.add(user)
            db.flush()
            team_a = Team(name="Ingest A", created_by=user.id)
            team_b = Team(name="Ingest B", created_by=user.id)
            db.add_all([team_a, team_b])
            db.flush()
            common = dict(title="Same incident", source="monitor", severity="high", priority="high", idempotency_key="shared-key")
            db.info["team_id"] = team_a.id
            incident_a = create_incident(db, IncidentCreate(**common), actor="test")["incident"]
            db.info["team_id"] = team_b.id
            incident_b = create_incident(db, IncidentCreate(**common), actor="test")["incident"]
            assert incident_a.id != incident_b.id
            assert incident_a.fingerprint == incident_b.fingerprint
            # A same-team retry remains idempotent and returns only its team's row.
            retry_b = create_incident(db, IncidentCreate(**common), actor="test")["incident"]
            assert retry_b.id == incident_b.id
            db.info.pop("team_id", None)
            assert db.query(Incident).filter_by(fingerprint=incident_a.fingerprint).count() == 2
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_m8_client_reads_authentication_and_team_context_from_environment(monkeypatch):
    import httpx
    from incidentforce.client import IncidentForceClient
    from incidentforce.config import ClientConfig

    observed = {}
    def handler(request):
        observed.update(request.headers)
        return httpx.Response(200, json={"status": "healthy"})

    monkeypatch.setenv("INCIDENTFORCE_API_TOKEN", "sample-token-for-test")
    monkeypatch.setenv("INCIDENTFORCE_TEAM_ID", "team-123")
    config = ClientConfig.from_env(api_url="http://localhost:8000")
    with IncidentForceClient(config, transport=httpx.MockTransport(handler)) as client:
        assert client.request("GET", "/health") == {"status": "healthy"}
    assert observed["authorization"] == "Bearer sample-token-for-test"
    assert observed["x-incidentforce-team"] == "team-123"


def test_auth_endpoints_fail_safely_without_signing_secret(monkeypatch):
    monkeypatch.delenv("INCIDENTFORCE_SECRET_KEY", raising=False)
    client, _factory, engine = _client()
    try:
        response = client.post("/api/v1/auth/register", json={"email": "owner@example.com", "display_name": "Owner", "password": "a-long-test-password"})
        assert response.status_code == 503
        assert "INCIDENTFORCE_SECRET_KEY" in response.json()["detail"]
    finally:
        client.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
