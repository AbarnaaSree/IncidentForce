import socket
import tempfile
import os

import httpx
import pytest

from app.database import Base
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Website, Incident
from app.services.website_monitor_service import (
    perform_check,
    validate_url,
    record_check,
    run_health_check,
    _is_blocked_ip,
    CheckResult,
    process_check_result,
)
from app.services.website_monitor_service import (
    _resolve_ips,
    resolve_public_destination,
    MAX_REDIRECTS,
)
from app.services.website_monitor_service import (
    PinnedHTTPConnection,
    PinnedHTTPSConnection,
    MAX_REDIRECTS,
)

def _make_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    return engine, Session, path

def _mock_pinned_request(monkeypatch, status, body, location=None):
    from app.services import website_monitor_service

    monkeypatch.setattr(
        website_monitor_service,
        "_request_pinned",
        lambda url, timeout: (status, location, body),
    )

def test_blocked_ips():
    assert _is_blocked_ip("127.0.0.1")
    assert _is_blocked_ip("10.0.0.1")
    assert _is_blocked_ip("169.254.169.254")


def test_validate_url_invalid_scheme():
    with pytest.raises(ValueError):
        validate_url("ftp://example.com")


def test_validate_url_localhost():
    with pytest.raises(ValueError):
        validate_url("http://localhost/")



def test_success(monkeypatch):
    _mock_pinned_request(monkeypatch, 200, b"ok")

    w = Website(
        name="t",
        url="http://example.com",
        timeout_seconds=5,
        expected_status_codes=[200],
    )
    r = perform_check(w)

    assert r.available is True
    assert r.status_code == 200

def test_unexpected_status(monkeypatch):
    _mock_pinned_request(monkeypatch, 500, b"err")

    w = Website(
        name="t",
        url="http://example.com",
        timeout_seconds=5,
        expected_status_codes=[200],
    )
    r = perform_check(w)

    assert r.available is False
    assert r.error_category == "unexpected_status"

def test_content_mismatch(monkeypatch):
    _mock_pinned_request(monkeypatch, 200, b"hello")

    w = Website(
        name="t",
        url="http://example.com",
        timeout_seconds=5,
        expected_status_codes=[200],
        expected_content="missing",
    )
    r = perform_check(w)

    assert r.available is False
    assert r.error_category == "content_mismatch"

def test_timeout(monkeypatch):
    import socket
    from app.services import website_monitor_service

    def timeout_request(url, timeout):
        raise socket.timeout("timeout")

    monkeypatch.setattr(
        website_monitor_service,
        "_request_pinned",
        timeout_request,
    )

    w = Website(
        name="t",
        url="http://example.com",
        timeout_seconds=5,
    )
    r = perform_check(w)

    assert r.available is False
    assert r.error_category == "timeout"


def test_persistence():
    engine, Session, path = _make_db()
    db = Session()
    w = Website(name="t", url="https://example.com")
    db.add(w)
    db.commit()
    from app.services.website_monitor_service import CheckResult
    res = CheckResult(True, 200, 10, None, None)
    check = record_check(w, res, db=db)
    assert check.id is not None
    db.expire_all()
    w3 = db.get(Website, w.id)
    assert w3.status == "healthy"
    db.close()
    engine.dispose()
    os.remove(path)


def _create_incident_test_website(db):
    website = Website(
        name="Incident Test Website",
        url="https://example.com",
        enabled=True,
        interval_seconds=60,
        timeout_seconds=5,
        expected_status_codes=[200],
    )
    db.add(website)
    db.commit()
    db.refresh(website)
    return website


def _process_failed_check(db, website):
    result = CheckResult(
        available=False,
        status_code=None,
        response_time_ms=100,
        error_category="timeout",
        error_message="Request timed out",
    )
    return process_check_result(db, website, result)


def _get_website_incidents(db):
    return (
        db.query(Incident)
        .filter(Incident.source == "website_monitoring")
        .all()
    )


def test_first_failure_does_not_create_incident():
    engine, Session, path = _make_db()
    db = Session()

    try:
        website = _create_incident_test_website(db)

        _process_failed_check(db, website)

        incidents = _get_website_incidents(db)

        assert len(incidents) == 0

    finally:
        db.close()
        engine.dispose()
        os.remove(path)


def test_second_consecutive_failure_creates_incident():
    engine, Session, path = _make_db()
    db = Session()

    try:
        website = _create_incident_test_website(db)

        _process_failed_check(db, website)
        _process_failed_check(db, website)

        incidents = _get_website_incidents(db)

        assert len(incidents) == 1
        assert incidents[0].status == "detected"
        assert incidents[0].title == (
            f"Website unavailable: {website.name}"
        )

    finally:
        db.close()
        engine.dispose()
        os.remove(path)


def test_repeated_failures_reuse_same_incident():
    engine, Session, path = _make_db()
    db = Session()

    try:
        website = _create_incident_test_website(db)

        _process_failed_check(db, website)
        _process_failed_check(db, website)

        first_incident = _get_website_incidents(db)[0]

        # Another failure during the same outage.
        _process_failed_check(db, website)

        incidents = _get_website_incidents(db)

        assert len(incidents) == 1
        assert incidents[0].id == first_incident.id

    finally:
        db.close()
        engine.dispose()
        os.remove(path)


def test_recovery_and_new_outage_create_separate_incidents():
    engine, Session, path = _make_db()
    db = Session()

    try:
        website = _create_incident_test_website(db)

        # First outage.
        _process_failed_check(db, website)
        _process_failed_check(db, website)

        first_incident = _get_website_incidents(db)[0]
        first_incident_id = first_incident.id

        # Website recovers.
        recovery_result = CheckResult(
            available=True,
            status_code=200,
            response_time_ms=25,
            error_category=None,
            error_message=None,
        )
        process_check_result(db, website, recovery_result)

        db.refresh(first_incident)

        assert first_incident.status == "resolved"

        # A completely new outage begins.
        _process_failed_check(db, website)
        _process_failed_check(db, website)

        incidents = _get_website_incidents(db)

        assert len(incidents) == 2

        second_incident = next(
            incident
            for incident in incidents
            if incident.id != first_incident_id
        )

        assert second_incident.status == "detected"
        assert second_incident.fingerprint != first_incident.fingerprint

    finally:
        db.close()
        engine.dispose()
        os.remove(path)

def test_blocked_ipv6_addresses():
    assert _is_blocked_ip("::1")
    assert _is_blocked_ip("fc00::1")
    assert _is_blocked_ip("fe80::1")
    assert _is_blocked_ip("ff02::1")


def test_mixed_public_private_dns_rejected(monkeypatch):
    def fake_getaddrinfo(host, port, type):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", port)),
        ]

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        fake_getaddrinfo,
    )

    with pytest.raises(ValueError, match="Blocked destination"):
        _resolve_ips("example.com", 443)


def test_public_destination_rejects_private_ip(monkeypatch):
    def fake_getaddrinfo(host, port, type):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", port)),
        ]

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        fake_getaddrinfo,
    )

    with pytest.raises(ValueError, match="Blocked destination"):
        resolve_public_destination("https://example.com")


def test_https_to_http_redirect_rejected(monkeypatch):
    from app.services import website_monitor_service

    calls = []

    def fake_request(url, timeout):
        calls.append(url)
        return 301, "http://example.com", b""

    monkeypatch.setattr(
        website_monitor_service,
        "_request_pinned",
        fake_request,
    )

    website = Website(
        name="Secure Website",
        url="https://example.com",
        timeout_seconds=5,
        expected_status_codes=[200],
    )

    result = perform_check(website)

    assert result.available is False
    assert result.error_category == "validation_error"
    assert len(calls) == 1

def test_http_connection_uses_pinned_ip(monkeypatch):
    from app.services import website_monitor_service

    captured = {}

    def fake_create_connection(address, timeout):
        captured["address"] = address
        captured["timeout"] = timeout
        return object()

    monkeypatch.setattr(
        website_monitor_service.socket,
        "create_connection",
        fake_create_connection,
    )

    conn = PinnedHTTPConnection(
        "example.com",
        80,
        "93.184.216.34",
        5,
    )
    conn.connect()

    assert captured["address"] == ("93.184.216.34", 80)
    assert captured["timeout"] == 5


def test_https_connection_preserves_original_hostname(monkeypatch):
    from app.services import website_monitor_service

    captured = {}

    class FakeContext:
        def wrap_socket(self, raw_socket, server_hostname):
            captured["server_hostname"] = server_hostname
            return raw_socket

    raw_socket = object()

    monkeypatch.setattr(
        website_monitor_service.socket,
        "create_connection",
        lambda address, timeout: raw_socket,
    )

    conn = PinnedHTTPSConnection(
        "example.com",
        443,
        "93.184.216.34",
        5,
    )
    conn._context = FakeContext()
    conn.connect()

    assert captured["server_hostname"] == "example.com"


def test_redirect_to_private_destination_rejected(monkeypatch):
    from app.services import website_monitor_service

    original_request = website_monitor_service._request_pinned
    calls = []

    def fake_getaddrinfo(host, port, type):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", port)),
        ]

    def controlled_request(url, timeout):
        calls.append(url)

        if len(calls) == 1:
            return 302, "http://internal.example", b""

        return original_request(url, timeout)

    monkeypatch.setattr(
        website_monitor_service.socket,
        "getaddrinfo",
        fake_getaddrinfo,
    )
    monkeypatch.setattr(
        website_monitor_service,
        "_request_pinned",
        controlled_request,
    )

    website = Website(
        name="Redirect Test",
        url="http://example.com",
        timeout_seconds=5,
    )

    result = perform_check(website)

    assert result.available is False
    assert result.error_category == "validation_error"
    assert len(calls) == 2


def test_redirect_limit_enforced(monkeypatch):
    from app.services import website_monitor_service

    calls = []

    def redirect_forever(url, timeout):
        calls.append(url)
        return 302, "http://example.com/redirect", b""

    monkeypatch.setattr(
        website_monitor_service,
        "_request_pinned",
        redirect_forever,
    )

    website = Website(
        name="Redirect Loop",
        url="http://example.com",
        timeout_seconds=5,
    )

    result = perform_check(website)

    assert result.available is False
    assert result.error_category == "too_many_redirects"
    assert len(calls) == MAX_REDIRECTS + 1

def test_tls_certificate_error(monkeypatch):
    import ssl
    from app.services import website_monitor_service

    def fail_tls(url, timeout):
        raise ssl.SSLCertVerificationError(
            "certificate verification failed"
        )

    monkeypatch.setattr(
        website_monitor_service,
        "_request_pinned",
        fail_tls,
    )

    website = Website(
        name="TLS Test",
        url="https://example.com",
        timeout_seconds=5,
    )

    result = perform_check(website)

    assert result.available is False
    assert result.error_category == "tls_error"


def test_oversized_response_rejected(monkeypatch):
    from app.services import website_monitor_service

    class FakeResponse:
        status = 200

        def read(self, size):
            assert size == website_monitor_service.MAX_RESPONSE_BYTES + 1
            return b"x" * size

        def getheader(self, name):
            return None

    class FakeConnection:
        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return FakeResponse()

        def close(self):
            pass

    monkeypatch.setattr(
        website_monitor_service,
        "resolve_public_destination",
        lambda url: (
            "example.com",
            80,
            "http",
            "93.184.216.34",
        ),
    )
    monkeypatch.setattr(
        website_monitor_service,
        "PinnedHTTPConnection",
        lambda *args, **kwargs: FakeConnection(),
    )

    with pytest.raises(ValueError, match="size limit"):
        website_monitor_service._request_pinned(
            "http://example.com",
            5,
        )