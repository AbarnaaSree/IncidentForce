
from sqlalchemy.orm import sessionmaker

from backend.app.api import websites as websites_router
from backend.app.api.deps import get_db_session
from backend.app.models import Website
from backend.app.services.website_monitor_service import CheckResult


def test_manual_check_closes_request_session_before_health_check(
    client, db_session, monkeypatch
):
    website = Website(
        name="API Test Website",
        url="https://example.com",
        enabled=True,
        interval_seconds=60,
        timeout_seconds=5,
        expected_status_codes=[200],
    )
    db_session.add(website)
    db_session.commit()
    db_session.refresh(website)
    website_id = website.id

    RequestSessionLocal = sessionmaker(bind=db_session.get_bind())

    request_sessions = []
    session_closed = []

    def override_get_db_session():
        db = RequestSessionLocal()
        original_close = db.close

        def tracked_close(*args, **kwargs):
            session_closed.append(True)
            return original_close(*args, **kwargs)

        db.close = tracked_close
        request_sessions.append(db)

        try:
            yield db
        finally:
            db.close()

    client.app.dependency_overrides[get_db_session] = (
        override_get_db_session
    )

    def fake_run_health_check(website_arg):
        assert request_sessions, "Request session was not created"
        assert session_closed, (
            "Request session was not closed before health check"
        )
        assert website_arg.id == website_id

        return CheckResult(
            available=True,
            status_code=200,
            response_time_ms=25,
            error_category=None,
            error_message=None,
        )

    monkeypatch.setattr(
        websites_router,
        "run_health_check",
        fake_run_health_check,
    )

    try:
        response = client.post(
            f"/api/v1/websites/{website_id}/check"
        )
    finally:
        client.app.dependency_overrides.pop(
            get_db_session, None
        )

    assert response.status_code == 200
    assert response.json()["available"] is True
    assert response.json()["status_code"] == 200
