from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
import pytest
from mcp import Client, StdioServerParameters

from incidentforce.client import IncidentForceClient
from incidentforce.config import ClientConfig
from incidentforce.mcp_tools import MAX_TOOL_OUTPUT_CHARS, mcp
from incidentforce import mcp_tools


@pytest.fixture
def anyio_backend():
    return "asyncio"


def install_mock(monkeypatch, handler):
    def factory():
        return IncidentForceClient(ClientConfig(api_url="http://localhost:8000", timeout=2), transport=httpx.MockTransport(handler))

    monkeypatch.setattr(mcp_tools, "client_factory", factory)


EXPECTED_TOOLS = {
    "get_health",
    "list_incidents",
    "get_incident",
    "get_incident_events",
    "list_sessions",
    "get_session",
    "get_session_logs",
    "get_session_report",
    "list_websites",
    "get_website",
    "get_website_checks",
    "list_capabilities",
    "get_capability",
    "list_agent_types",
    "get_agent_type",
    "chat_with_incidentforce_ai",
    "investigate_incident",
}


@pytest.mark.anyio
async def test_mcp_initializes_and_registers_only_expected_read_and_advisory_tools():
    async with Client(mcp) as client:
        listed = await client.list_tools()
    names = {tool.name for tool in listed.tools}
    assert names == EXPECTED_TOOLS
    assert not any(token in name for name in names for token in ("start", "pause", "resume", "stop", "update", "delete", "check_website"))


@pytest.mark.anyio
async def test_mcp_tool_discovery_provides_descriptions_and_typed_pagination():
    async with Client(mcp) as client:
        listed = await client.list_tools()
    by_name = {tool.name: tool for tool in listed.tools}
    assert by_name["list_incidents"].description
    schema = by_name["list_incidents"].input_schema
    assert schema["properties"]["limit"]["type"] == "integer"
    assert schema["properties"]["limit"]["maximum"] == 100


@pytest.mark.anyio
async def test_mcp_success_returns_structured_real_api_response(monkeypatch):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json=[{"id": "inc-42", "status": "investigating"}])

    install_mock(monkeypatch, handler)
    async with Client(mcp) as client:
        result = await client.call_tool("list_incidents", {"skip": 4, "limit": 8, "severity": "high"})
    assert not result.is_error
    assert result.structured_content == {"result": [{"id": "inc-42", "status": "investigating"}]}
    assert requests[0].url.path == "/api/v1/incidents"
    assert dict(requests[0].url.params) == {"skip": "4", "limit": "8", "severity": "high"}


@pytest.mark.anyio
async def test_mcp_api_errors_are_safe_tool_errors(monkeypatch):
    def handler(_request):
        return httpx.Response(404, json={"detail": "secret customer description"})

    install_mock(monkeypatch, handler)
    async with Client(mcp) as client:
        result = await client.call_tool("get_incident", {"incident_id": "missing"})
    assert result.is_error
    content = " ".join(block.text for block in result.content if hasattr(block, "text"))
    assert "404" in content
    assert "secret customer description" not in content


@pytest.mark.anyio
async def test_mcp_tool_validation_rejects_oversized_page_before_http(monkeypatch):
    called = False

    def handler(_request):
        nonlocal called
        called = True
        return httpx.Response(200, json=[])

    install_mock(monkeypatch, handler)
    async with Client(mcp) as client:
        result = await client.call_tool("list_incidents", {"limit": 101})
    assert result.is_error
    assert not called


@pytest.mark.anyio
async def test_mcp_output_is_bounded_and_explicitly_truncated(monkeypatch):
    def handler(_request):
        return httpx.Response(200, json=[{"id": "inc-1", "description": "untrusted text " * 10_000}])

    install_mock(monkeypatch, handler)
    async with Client(mcp) as client:
        result = await client.call_tool("list_incidents", {})
    assert not result.is_error
    encoded = json.dumps(result.structured_content, ensure_ascii=False)
    assert len(encoded) < MAX_TOOL_OUTPUT_CHARS
    assert "truncated" in encoded


@pytest.mark.anyio
async def test_mcp_ai_tool_reuses_m7_chat_contract(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"response": "Compare event timing.", "model": "openrouter/free", "usage": None, "context_summary": "one event"})

    install_mock(monkeypatch, handler)
    async with Client(mcp) as client:
        result = await client.call_tool("chat_with_incidentforce_ai", {"message": "What should I compare?", "incident_id": "inc-1"})
    assert not result.is_error
    assert result.structured_content["response"] == "Compare event timing."
    assert seen[0].url.path == "/api/v1/ai/chat"
    assert json.loads(seen[0].content) == {"message": "What should I compare?", "incident_id": "inc-1"}


@pytest.mark.anyio
async def test_stdio_server_starts_and_exposes_discoverable_tools():
    executable = Path(sys.executable).with_name("incidentforce-mcp.exe" if os.name == "nt" else "incidentforce-mcp")
    params = StdioServerParameters(
        command=str(executable),
        args=[],
        cwd=None,
        env={},
    )
    async with Client(params) as client:
        listed = await client.list_tools()
    assert {tool.name for tool in listed.tools} == EXPECTED_TOOLS


@pytest.mark.anyio
async def test_every_registered_tool_maps_to_an_existing_api_route(monkeypatch):
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        list_path = request.url.path in {
            "/api/v1/incidents",
            "/api/v1/incidents/inc-1/events",
            "/api/v1/sessions",
            "/api/v1/sessions/ses-1/logs",
            "/api/v1/websites",
            "/api/v1/websites/site-1/checks",
            "/api/v1/capabilities",
            "/api/v1/capabilities/agents",
        }
        return httpx.Response(200, json=[] if list_path else {})

    install_mock(monkeypatch, handler)
    calls_to_make = [
        ("get_health", {}, "GET", "/health"),
        ("list_incidents", {}, "GET", "/api/v1/incidents"),
        ("get_incident", {"incident_id": "inc-1"}, "GET", "/api/v1/incidents/inc-1"),
        ("get_incident_events", {"incident_id": "inc-1"}, "GET", "/api/v1/incidents/inc-1/events"),
        ("list_sessions", {}, "GET", "/api/v1/sessions"),
        ("get_session", {"session_id": "ses-1"}, "GET", "/api/v1/sessions/ses-1"),
        ("get_session_logs", {"session_id": "ses-1"}, "GET", "/api/v1/sessions/ses-1/logs"),
        ("get_session_report", {"session_id": "ses-1"}, "GET", "/api/v1/sessions/ses-1/report"),
        ("list_websites", {}, "GET", "/api/v1/websites"),
        ("get_website", {"website_id": "site-1"}, "GET", "/api/v1/websites/site-1"),
        ("get_website_checks", {"website_id": "site-1"}, "GET", "/api/v1/websites/site-1/checks"),
        ("list_capabilities", {}, "GET", "/api/v1/capabilities"),
        ("get_capability", {"capability_id": "cap-1"}, "GET", "/api/v1/capabilities/cap-1"),
        ("list_agent_types", {}, "GET", "/api/v1/capabilities/agents"),
        ("get_agent_type", {"agent_type": "investigation"}, "GET", "/api/v1/capabilities/agents/investigation"),
        ("chat_with_incidentforce_ai", {"message": "Question?"}, "POST", "/api/v1/ai/chat"),
        ("investigate_incident", {"incident_id": "inc-1"}, "POST", "/api/v1/ai/incidents/inc-1/investigate"),
    ]
    async with Client(mcp) as client:
        for name, arguments, _method, _path in calls_to_make:
            result = await client.call_tool(name, arguments)
            assert not result.is_error, f"{name}: {result.content}"
    assert calls == [(method, path) for _name, _arguments, method, path in calls_to_make]
