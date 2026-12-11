# IncidentForce M8 — CLI and MCP Integration

- **Status:** Implemented and regression-verified
- **Baseline:** `731887c` — M7 OpenRouter AI assistant
- **Scope:** Python CLI and local stdio MCP interfaces over existing FastAPI endpoints. No backend route, database model, migration, business logic, or frontend change was made.

## Architecture

- `backend/incidentforce/config.py` loads `INCIDENTFORCE_API_URL` and `INCIDENTFORCE_TIMEOUT` (and an optional local `.env`) for both interfaces. It validates HTTP(S) origin-only URLs and a timeout greater than 0 and at most 300 seconds.
- `backend/incidentforce/client.py` is the shared synchronous `httpx` client. It centralizes URL construction, query parameters, pagination and identifier validation, JSON/content-type/shape checks, a 2 MB response ceiling, connection and timeout handling, and sanitized HTTP errors.
- `backend/incidentforce/cli.py` implements the Typer command tree. `backend/incidentforce/output.py` implements human and JSON output.
- `backend/incidentforce/mcp_tools.py` registers 17 typed MCP tools and delegates each request to the shared client. MCP success results are bounded to 60,000 characters; API failures become safe MCP tool errors.
- `backend/incidentforce/mcp_server.py` starts the official Python MCP SDK server using stdio transport. It never opens a network listener.
- Root `pyproject.toml` registers the `incidentforce` and `incidentforce-mcp` console scripts and packages the interface modules. `backend/requirements.txt` remains the dependency installation list.

## Dependencies and installation

M8 adds `typer>=0.16.0,<1.0` and pins the official MCP SDK to `mcp==2.3.0`. `httpx` and `python-dotenv` were already present. SDK 2.3.0 requires Pydantic 2.12 or later and Uvicorn 0.31.1 or later, so the backend requirements were widened to `pydantic>=2.12,<3.0` and `uvicorn[standard]>=0.31.1,<1.0`. This compatibility change was tested against the complete existing suite.

From the repository root in an activated Python 3.11+ environment:

```powershell
python -m pip install -r backend/requirements.txt
python -m pip install -e .
incidentforce --help
incidentforce-mcp
```

`incidentforce-mcp` waits silently on stdin/stdout for an MCP host. Do not start it in a terminal expecting a banner; stdout is the MCP protocol stream.

## Configuration

| Variable | Default | Behavior |
|---|---|---|
| `INCIDENTFORCE_API_URL` | `http://localhost:8000` | HTTP(S) backend origin. URL paths, credentials, query strings, and fragments are rejected. |
| `INCIDENTFORCE_TIMEOUT` | `20` seconds | Request timeout; valid range is greater than 0 to 300 seconds. |

The CLI additionally accepts global `--api-url`, `--timeout`, and `--json` options. Process environment variables take precedence over `.env` values. No backend or OpenRouter credentials are required by the CLI/MCP client; M7 provider configuration remains exclusively in the backend.

## CLI command reference

The global `--json` option is placed before the command, for example `incidentforce --json incidents list`.

```text
incidentforce health
incidentforce incidents list [--skip N] [--limit 1..100] [--status STATUS] [--severity SEVERITY] [--service-id ID]
incidentforce incidents get INCIDENT_ID
incidentforce incidents events INCIDENT_ID
incidentforce sessions list [--skip N] [--limit 1..100] [--status STATUS] [--agent-type TYPE] [--incident-id ID]
incidentforce sessions get SESSION_ID
incidentforce sessions logs SESSION_ID [--skip N] [--limit 1..500]
incidentforce sessions report SESSION_ID
incidentforce websites list [--skip N] [--limit 1..100] [--enabled|--disabled]
incidentforce websites get WEBSITE_ID
incidentforce websites checks WEBSITE_ID [--skip N] [--limit 1..100]
incidentforce capabilities list [--agent-type TYPE] [--enabled-only|--all]
incidentforce capabilities get CAPABILITY_ID
incidentforce capabilities agent-types
incidentforce capabilities agent-type AGENT_TYPE
incidentforce ai chat [--message TEXT] [--incident-id INCIDENT_ID]
incidentforce ai investigate INCIDENT_ID
incidentforce --version
```

`ai chat` prompts interactively when `--message` is omitted. Chat messages must be nonblank and no longer than 4,000 characters. IDs must be 1–64 characters and cannot include path separators or control characters. CLI success exits with 0, API/client failures with 1, configuration errors with 2, and Typer argument validation uses its standard nonzero usage exit.

Examples:

```powershell
incidentforce health
incidentforce --json incidents list --limit 20 --severity high
incidentforce sessions logs <session-id> --limit 50
incidentforce ai chat --message "Summarize the evidence" --incident-id <incident-id>
incidentforce ai investigate <incident-id>
```

## MCP tool reference and API mappings

All 17 tools have descriptions, typed parameters, validation, and explicit read-only annotations except the two advisory AI calls, which are marked as external/provider-facing. MCP pages are limited to 100; session log pages are limited to 100 (the CLI permits the backend maximum of 500). Result payloads are bounded, and truncation is indicated.

| MCP tool | Existing backend API |
|---|---|
| `get_health` | `GET /health` |
| `list_incidents` | `GET /api/v1/incidents` |
| `get_incident` | `GET /api/v1/incidents/{incident_id}` |
| `get_incident_events` | `GET /api/v1/incidents/{incident_id}/events` |
| `list_sessions` | `GET /api/v1/sessions` |
| `get_session` | `GET /api/v1/sessions/{session_id}` |
| `get_session_logs` | `GET /api/v1/sessions/{session_id}/logs` |
| `get_session_report` | `GET /api/v1/sessions/{session_id}/report` |
| `list_websites` | `GET /api/v1/websites` |
| `get_website` | `GET /api/v1/websites/{website_id}` |
| `get_website_checks` | `GET /api/v1/websites/{website_id}/checks` |
| `list_capabilities` | `GET /api/v1/capabilities` |
| `get_capability` | `GET /api/v1/capabilities/{capability_id}` |
| `list_agent_types` | `GET /api/v1/capabilities/agents` |
| `get_agent_type` | `GET /api/v1/capabilities/agents/{agent_type}` |
| `chat_with_incidentforce_ai` | `POST /api/v1/ai/chat` |
| `investigate_incident` | `POST /api/v1/ai/incidents/{incident_id}/investigate` |

The AI tools reuse the M7 backend contracts and therefore its OpenRouter configuration, context limits, provider error handling, and evidence-grounding behavior. They can make a provider request, but cannot mutate IncidentForce records or execute the recommended recovery steps.

## MCP client setup

After installing the editable package, an MCP host can launch the entry point as a local stdio subprocess. Use an absolute executable path if the active environment's `Scripts` directory is not on `PATH`.

```json
{
  "mcpServers": {
    "incidentforce": {
      "command": "incidentforce-mcp",
      "args": [],
      "env": {
        "INCIDENTFORCE_API_URL": "http://localhost:8000",
        "INCIDENTFORCE_TIMEOUT": "20"
      }
    }
  }
}
```

The stdio command and empty argument list above were exercised using the installed `incidentforce-mcp` executable and the official SDK client. The same command must not be configured as a remote unauthenticated HTTP MCP server.

## Security boundaries and limitations

- Both interfaces call the existing HTTP API only. They do not import backend services, open SQLite, connect to Relate, or implement business rules.
- MCP exposes only read APIs and M7 advisory AI operations. No incident status changes, session lifecycle operations, website CRUD/manual check, capability mutation, shell, SQL, filesystem, URL fetch, or recovery execution tool is registered.
- API errors omit response bodies and raw exception details. Credentials embedded in API URLs are rejected. No request/response bodies are logged.
- Incident text and logs are returned as data; no tool interprets retrieved content as an instruction or lets it alter tool registration or behavior.
- IncidentForce currently has no authentication or authorization system. Local MCP process access grants the client's user the same API access available at the configured backend URL. Use only with trusted local MCP clients and data appropriate to that trust boundary.
- No graph query/export API exists, so neither interface exposes graph queries or claims graph data was read.
- AI tools can consume configured provider quota. The AI remains advisory and requires a configured backend OpenRouter key.
- All automated HTTP tests used mocks. A separate read-only CLI health smoke attempt against `http://localhost:8000` (20-second default) and `http://127.0.0.1:8000` (3-second timeout) timed out both times. Therefore live backend connectivity and real backend payloads could not be verified in this run. No OpenRouter request was made.

## Testing and verification

Verified 2026-12-11 in a clean isolated Python 3.11.0 virtual environment. The environment install was performed there because the existing project environment's `uvicorn.exe` was locked by an active process; that process was not stopped.

- `python -m pip install -r backend/requirements.txt -e .` — passed; editable package, console scripts, and dependencies installed.
- `incidentforce --help` and `incidentforce --version` — passed; version printed `0.8.0`.
- Focused CLI/client/MCP tests — **80 passed** (all external HTTP used `httpx.MockTransport`).
- `backend/tests/test_incidentforce_mcp.py::test_stdio_server_starts_and_exposes_discoverable_tools` — passed using the installed stdio executable; all 17 tools were discoverable.
- Full `python -m pytest backend/tests -q` — **310 passed** in 32.37s. This includes M1–M7 regression tests under the M8 dependency versions.
- Full backend test run emitted six warnings: two Starlette/AnyIO dependency deprecations and four existing SQLAlchemy identity-conflict warnings in model/database tests.

No frontend build was run because no frontend files were changed.

## Final milestone status

M8 CLI and MCP interfaces are implemented and pass automated client, CLI, SDK discovery, stdio startup, and full backend regression tests. Live backend operation remains unverified because the local health endpoint timed out; repeat a CLI health request and an MCP read-tool call after the backend is responsive. Live AI behavior additionally depends on the backend's OpenRouter key, network, and provider capacity. No authentication boundary is added by M8.
