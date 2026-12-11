from __future__ import annotations

import json
import httpx
import pytest

from typer.testing import CliRunner

from incidentforce import cli
from incidentforce.client import IncidentForceClient
from incidentforce.config import ClientConfig


runner = CliRunner()


def install_mock(monkeypatch, handler):
    def factory(config):
        return IncidentForceClient(config, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(cli, "client_factory", factory)


def test_root_help_and_version():
    help_result = runner.invoke(cli.app, ["--help"])
    assert help_result.exit_code == 0
    assert "incidents" in help_result.stdout
    assert "sessions" in help_result.stdout
    version_result = runner.invoke(cli.app, ["--version"])
    assert version_result.exit_code == 0
    assert version_result.stdout.strip() == cli.__version__


def test_incident_list_json_and_filters(monkeypatch):
    captured = {}

    def handler(request):
        captured["url"] = request.url
        return httpx.Response(200, json=[{"id": "inc-1", "status": "investigating"}])

    install_mock(monkeypatch, handler)
    result = runner.invoke(cli.app, ["--json", "--api-url", "http://localhost:8123", "incidents", "list", "--skip", "5", "--limit", "7", "--status", "investigating", "--severity", "high", "--service-id", "payments"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == [{"id": "inc-1", "status": "investigating"}]
    assert captured["url"].host == "localhost" and captured["url"].port == 8123
    assert dict(captured["url"].params) == {"skip": "5", "limit": "7", "status": "investigating", "severity": "high", "service_id": "payments"}


def test_human_readable_empty_state(monkeypatch):
    install_mock(monkeypatch, lambda _request: httpx.Response(200, json=[]))
    result = runner.invoke(cli.app, ["incidents", "list"])
    assert result.exit_code == 0
    assert "No records found" in result.stdout


def test_incident_get_and_missing_argument_is_rejected(monkeypatch):
    seen = []
    install_mock(monkeypatch, lambda request: (seen.append(request), httpx.Response(200, json={"id": "inc-1"}))[1])
    result = runner.invoke(cli.app, ["incidents", "get", "inc-1"])
    assert result.exit_code == 0
    assert seen[0].url.path == "/api/v1/incidents/inc-1"
    missing = runner.invoke(cli.app, ["incidents", "get"])
    assert missing.exit_code != 0


def test_session_logs_and_website_checks_forward_pagination(monkeypatch):
    seen = []
    install_mock(monkeypatch, lambda request: (seen.append(request), httpx.Response(200, json=[]))[1])
    logs = runner.invoke(cli.app, ["sessions", "logs", "session-1", "--skip", "2", "--limit", "25"])
    checks = runner.invoke(cli.app, ["websites", "checks", "site-1", "--skip", "4", "--limit", "10"])
    assert logs.exit_code == checks.exit_code == 0
    assert seen[0].url.path == "/api/v1/sessions/session-1/logs"
    assert dict(seen[0].url.params) == {"skip": "2", "limit": "25"}
    assert seen[1].url.path == "/api/v1/websites/site-1/checks"
    assert dict(seen[1].url.params) == {"skip": "4", "limit": "10"}


def test_capability_commands_and_human_output(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return httpx.Response(200, json=[{"agent_type": "investigation"}] if request.url.path.endswith("/agents") else {"agent_type": "investigation"})

    install_mock(monkeypatch, handler)
    result = runner.invoke(cli.app, ["capabilities", "agent-types"])
    assert result.exit_code == 0
    assert "agent_type: investigation" in result.stdout
    assert seen == ["/api/v1/capabilities/agents"]


def test_ai_chat_uses_m7_contract(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"response": "Review event timing.", "model": "openrouter/free", "usage": None, "context_summary": "Incident context used."})

    install_mock(monkeypatch, handler)
    result = runner.invoke(cli.app, ["--json", "ai", "chat", "--message", "What next?", "--incident-id", "inc-1"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["response"] == "Review event timing."
    assert seen[0].url.path == "/api/v1/ai/chat"
    assert json.loads(seen[0].content) == {"message": "What next?", "incident_id": "inc-1"}


def test_ai_investigation_uses_m7_endpoint(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"incident_id": "inc-1", "summary": "Insufficient evidence", "confirmed_facts": [], "root_cause_hypotheses": [], "supporting_evidence": [], "recommended_investigation_steps": [], "recommended_recovery_actions": [], "confidence": 0.1, "limitations": []})

    install_mock(monkeypatch, handler)
    result = runner.invoke(cli.app, ["ai", "investigate", "inc-1"])
    assert result.exit_code == 0, result.output
    assert seen[0].method == "POST"
    assert seen[0].url.path == "/api/v1/ai/incidents/inc-1/investigate"


def test_api_error_has_nonzero_exit_and_json_error_without_body(monkeypatch):
    install_mock(monkeypatch, lambda _request: httpx.Response(500, json={"detail": "private incident data"}))
    result = runner.invoke(cli.app, ["--json", "health"])
    assert result.exit_code == 1
    assert "HTTP 500" in json.loads(result.stdout)["error"]["message"]
    assert "private incident data" not in result.stdout


def test_invalid_environment_configuration_returns_exit_two(monkeypatch):
    monkeypatch.setenv("INCIDENTFORCE_API_URL", "ftp://not-supported")
    result = runner.invoke(cli.app, ["health"])
    assert result.exit_code == 2
    assert "Configuration error" in result.stderr


def test_invalid_cli_pagination_rejected_before_request(monkeypatch):
    called = False

    def handler(_request):
        nonlocal called
        called = True
        return httpx.Response(200, json=[])

    install_mock(monkeypatch, handler)
    result = runner.invoke(cli.app, ["incidents", "list", "--limit", "101"])
    assert result.exit_code != 0
    assert not called


@pytest.mark.parametrize(
    "args,http_method,path",
    [
        (["health"], "GET", "/health"),
        (["incidents", "get", "inc-1"], "GET", "/api/v1/incidents/inc-1"),
        (["incidents", "events", "inc-1"], "GET", "/api/v1/incidents/inc-1/events"),
        (["sessions", "list"], "GET", "/api/v1/sessions"),
        (["sessions", "get", "ses-1"], "GET", "/api/v1/sessions/ses-1"),
        (["sessions", "report", "ses-1"], "GET", "/api/v1/sessions/ses-1/report"),
        (["websites", "list"], "GET", "/api/v1/websites"),
        (["websites", "get", "site-1"], "GET", "/api/v1/websites/site-1"),
        (["capabilities", "list"], "GET", "/api/v1/capabilities"),
        (["capabilities", "get", "cap-1"], "GET", "/api/v1/capabilities/cap-1"),
        (["capabilities", "agent-type", "investigation"], "GET", "/api/v1/capabilities/agents/investigation"),
    ],
)
def test_cli_commands_call_existing_read_routes(monkeypatch, args, http_method, path):
    captured = []

    def handler(request):
        captured.append(request)
        is_list = path in {"/api/v1/incidents/inc-1/events", "/api/v1/sessions", "/api/v1/websites", "/api/v1/capabilities"}
        return httpx.Response(200, json=[] if is_list else {"id": "test"})

    install_mock(monkeypatch, handler)
    result = runner.invoke(cli.app, ["--json", *args])
    assert result.exit_code == 0, result.output
    assert captured[0].method == http_method
    assert captured[0].url.path == path
