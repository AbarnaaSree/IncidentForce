from __future__ import annotations

import httpx
import pytest
import json

from incidentforce.client import ApiError, ClientInputError, IncidentForceClient
from incidentforce.config import ClientConfig, ConfigurationError


def make_client(handler, *, api_url="http://localhost:8000"):
    return IncidentForceClient(ClientConfig(api_url=api_url, timeout=2), transport=httpx.MockTransport(handler))


def test_configuration_defaults_and_environment(monkeypatch):
    monkeypatch.setenv("INCIDENTFORCE_API_URL", "https://ops.example.test/")
    monkeypatch.setenv("INCIDENTFORCE_TIMEOUT", "12.5")
    config = ClientConfig.from_env()
    assert config.api_url == "https://ops.example.test"
    assert config.timeout == 12.5


@pytest.mark.parametrize("url", ["", "ftp://example.test", "http:///missing-host", "http://user:secret@example.test", "http://example.test/api", "http://example.test/?key=x", "http://example.test:99999"])
def test_invalid_api_url_is_rejected(url):
    with pytest.raises(ConfigurationError):
        ClientConfig.from_env(api_url=url, timeout=1)


@pytest.mark.parametrize("timeout", [0, -1, 301, "abc"])
def test_invalid_timeout_is_rejected(timeout):
    with pytest.raises(ConfigurationError):
        ClientConfig.from_env(api_url="http://localhost:8000", timeout=timeout)


def test_successful_request_and_incident_query_contract():
    captured = {}

    def handler(request):
        captured["url"] = request.url
        return httpx.Response(200, json=[{"id": "INC-1"}])

    with make_client(handler) as client:
        result = client.list_incidents(skip=10, limit=7, status="investigating", severity="high", service_id="svc-1")
    assert result == [{"id": "INC-1"}]
    assert captured["url"].path == "/api/v1/incidents"
    assert dict(captured["url"].params) == {"skip": "10", "limit": "7", "status": "investigating", "severity": "high", "service_id": "svc-1"}


def test_resource_ids_reject_path_separators_before_http():
    captured = []

    def handler(request):
        captured.append(request)
        return httpx.Response(200, json={"id": "x"})

    with make_client(handler) as client:
        with pytest.raises(ClientInputError, match="path separators"):
            client.get_incident("incident/one")
    assert not captured


def test_shared_client_calls_ai_chat_and_investigation_endpoints():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={"response": "advisory", "model": "openrouter/free"})

    with make_client(handler) as client:
        client.ai_chat("Check the timeline", incident_id="inc-1")
        client.investigate_incident("inc-1")
    assert calls[0].url.path == "/api/v1/ai/chat"
    assert json.loads(calls[0].content) == {"message": "Check the timeline", "incident_id": "inc-1"}
    assert calls[1].url.path == "/api/v1/ai/incidents/inc-1/investigate"


@pytest.mark.parametrize(
    "method,args,http_method,path,query",
    [
        ("health", {}, "GET", "/health", {}),
        ("get_incident", {"incident_id": "inc-1"}, "GET", "/api/v1/incidents/inc-1", {}),
        ("get_incident_events", {"incident_id": "inc-1"}, "GET", "/api/v1/incidents/inc-1/events", {}),
        ("list_sessions", {"skip": 2, "limit": 3, "status": "running", "agent_type": "investigation", "incident_id": "inc-1"}, "GET", "/api/v1/sessions", {"skip": "2", "limit": "3", "status": "running", "agent_type": "investigation", "incident_id": "inc-1"}),
        ("get_session", {"session_id": "ses-1"}, "GET", "/api/v1/sessions/ses-1", {}),
        ("get_session_logs", {"session_id": "ses-1", "skip": 1, "limit": 500}, "GET", "/api/v1/sessions/ses-1/logs", {"skip": "1", "limit": "500"}),
        ("get_session_report", {"session_id": "ses-1"}, "GET", "/api/v1/sessions/ses-1/report", {}),
        ("list_websites", {"skip": 0, "limit": 15, "enabled": False}, "GET", "/api/v1/websites", {"skip": "0", "limit": "15", "enabled": "false"}),
        ("get_website", {"website_id": "site-1"}, "GET", "/api/v1/websites/site-1", {}),
        ("get_website_checks", {"website_id": "site-1", "skip": 2, "limit": 10}, "GET", "/api/v1/websites/site-1/checks", {"skip": "2", "limit": "10"}),
        ("list_capabilities", {"agent_type": "investigation", "enabled_only": True}, "GET", "/api/v1/capabilities", {"agent_type": "investigation", "enabled_only": "true"}),
        ("get_capability", {"capability_id": "cap-1"}, "GET", "/api/v1/capabilities/cap-1", {}),
        ("list_agent_types", {}, "GET", "/api/v1/capabilities/agents", {}),
        ("get_agent_type", {"agent_type": "investigation"}, "GET", "/api/v1/capabilities/agents/investigation", {}),
        ("investigate_incident", {"incident_id": "inc-1"}, "POST", "/api/v1/ai/incidents/inc-1/investigate", {}),
    ],
)
def test_all_shared_client_resource_methods_use_existing_routes(method, args, http_method, path, query):
    captured = []

    def handler(request):
        captured.append(request)
        is_list = method in {"get_incident_events", "list_sessions", "get_session_logs", "list_websites", "get_website_checks", "list_capabilities", "list_agent_types"}
        return httpx.Response(200, json=[] if is_list else {})

    with make_client(handler) as client:
        getattr(client, method)(**args)
    assert captured[0].method == http_method
    assert captured[0].url.path == path
    assert dict(captured[0].url.params) == query


@pytest.mark.parametrize("skip,limit", [(-1, 10), (0, 0), (0, 101), (1_000_001, 1)])
def test_pagination_is_bounded_before_http(skip, limit):
    called = False

    def handler(_request):
        nonlocal called
        called = True
        return httpx.Response(200, json=[])

    with make_client(handler) as client, pytest.raises(ClientInputError):
        client.list_incidents(skip=skip, limit=limit)
    assert not called


@pytest.mark.parametrize("exception,code", [(httpx.ConnectError("secret"), "backend_unavailable"), (httpx.TimeoutException("secret"), "request_timeout")])
def test_connection_and_timeout_errors_are_sanitized(exception, code):
    def handler(_request):
        raise exception

    with make_client(handler) as client, pytest.raises(ApiError) as caught:
        client.health()
    assert caught.value.code == code
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422, 429, 500, 503])
def test_http_errors_are_safe_and_do_not_echo_response_content(status):
    def handler(_request):
        return httpx.Response(status, json={"detail": {"detail": "customer secret content", "code": "not_found"}})

    with make_client(handler) as client, pytest.raises(ApiError) as caught:
        client.health()
    assert caught.value.status_code == status
    assert "customer secret content" not in str(caught.value)
    assert caught.value.code == "not_found"


def test_invalid_json_response_is_reported():
    def handler(_request):
        return httpx.Response(200, content=b"not json", headers={"content-type": "application/json"})

    with make_client(handler) as client, pytest.raises(ApiError, match="invalid JSON"):
        client.health()


def test_wrong_content_type_and_response_shape_are_reported():
    def html_handler(_request):
        return httpx.Response(200, text="<html/>", headers={"content-type": "text/html"})

    with make_client(html_handler) as client, pytest.raises(ApiError, match="content type"):
        client.health()

    def shape_handler(_request):
        return httpx.Response(200, json={"id": "one"})

    with make_client(shape_handler) as client, pytest.raises(ApiError, match="expected a list"):
        client.list_incidents()


def test_oversized_response_is_rejected():
    def handler(_request):
        return httpx.Response(200, json={"text": "x" * 2_000_100})

    with make_client(handler) as client, pytest.raises(ApiError, match="2 MB"):
        client.health()


def test_ai_message_validation_happens_locally():
    called = False

    def handler(_request):
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    with make_client(handler) as client, pytest.raises(ClientInputError):
        client.ai_chat("  ")
    with make_client(handler) as client, pytest.raises(ClientInputError):
        client.ai_chat("x" * 4001)
    assert not called
