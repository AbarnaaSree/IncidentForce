# IncidentForce

**Evidence-led incident response, shared operational context, and human-governed actions.**

IncidentForce brings incident intake, website monitoring, agent-session tracking, investigation guidance, team permissions, approvals, and audit history into one workspace. It is an operational coordination platform for SRE and incident-response teams—not a monitoring vendor, autonomous recovery engine, or graph-query product.

## Project status

| Area | Status |
|---|---|
| Backend | M1–M10 implementation is present; SQLite/Alembic, FastAPI, and Relate outbox integration are in place. |
| Frontend | React and TypeScript workspace with dashboard, incident, session, website, AI, governance, report, team, and graph-explorer routes. |
| AI | OpenRouter chat and structured, evidence-referenced incident investigations. Advisory only. |
| Tests | 328 backend tests passed; 36 AI tests passed. TypeScript and production build passed. |
| Demo | **Ready with limitations.** HTTP integration flows were exercised; full browser-based visual and console verification was not completed. |
| Production | Not production-ready until edge login rate limiting and deployment-specific storage, backup, and process checks are in place. |

Last reviewed: **December 11, 2026**.

The implementation deliberately separates recommendations from execution. Specialized agents do not yet autonomously investigate, change state, or run recovery. The application does not expose a Relate graph-read API, and website monitoring is limited to registered URL checks rather than general infrastructure metrics or third-party alert integrations.

## What IncidentForce enables

1. Accept incident records through an authenticated API and detect same-team duplicates with fingerprints and idempotency keys.
2. Register URLs for scheduled HTTP/HTTPS checks and review recorded check history.
3. Track sessions for the registered agent types, associate sessions with incidents, and retain lifecycle logs and reports.
4. Inspect the capability registry and validate capability/permission metadata.
5. Ask OpenRouter for general response guidance or request a structured incident investigation grounded in bounded SQLite records.
6. Create team-scoped approval requests and record an authorized human decision.
7. Review notifications, operational summaries, and audit history.
8. Access permitted backend operations through the web app, Python CLI, or read-only/advisory MCP tools.

IncidentForce does not connect to an external monitoring platform by default. Monitoring checks registered websites; incident records may also be submitted by a trusted integration using the incident API.

## Architecture

```mermaid
flowchart LR
  Human[Responder] --> Web[React + TypeScript workspace]
  Integrations[Monitoring or operator clients] -->|Authenticated REST| API[FastAPI]
  CLI[Python CLI] -->|HTTP client| API
  MCP[Local stdio MCP server] -->|HTTP client| API
  Web -->|HTTP / Vite proxy in development| API

  API --> Incidents[Incident ingestion and lifecycle]
  API --> Sessions[Agent session lifecycle]
  API --> Websites[Website monitoring API]
  API --> Governance[Teams, approvals, audit, notifications]
  API --> AI[Advisory AI endpoints]

  Incidents --> SQLite[(SQLite operational source of truth)]
  Sessions --> SQLite
  Websites --> SQLite
  Governance --> SQLite
  Websites --> Scheduler[Background monitoring scheduler]
  Scheduler --> Websites

  Incidents --> Outbox[GraphSyncOutbox]
  Outbox --> Writer[Single Relate writer thread]
  Writer --> Relate[(Embedded Relate graph projection)]

  AI --> Context[Bounded, read-only SQLite context]
  Context --> OpenRouter[OpenRouter chat completions]
  OpenRouter --> AI
```

The web UI, CLI, and MCP call the FastAPI API. CLI and MCP use a shared HTTP client; they do not open SQLite or Relate directly. AI context is assembled from bounded, related operational records in SQLite. Relate is not queried by the current AI workflow or Graph Explorer.

## How Relate is used

SQLite is the operational source of truth for incidents, teams, sessions, monitoring checks, approvals, notifications, and audit events. Incident changes write outbox records in the same SQLite transaction. A dedicated writer thread serializes graph synchronization through the one thread-bound Relate connection. Pending outbox work is recovered at startup and retried through the existing synchronization service.

The current graph projection contains incident nodes and, when an incident resolves to a known service, service nodes and `AFFECTS` relationships. It is a synchronization target, not a second operational database. Agent sessions, approvals, and AI findings are not currently available through graph traversal in the app.

Relate is embedded and enforces a single writer per store. Run one backend worker/process per Relate store. The frontend Graph Explorer is an honest capability page: it explains that a read-only graph API is not available and does not fabricate graph results.

## Agent sessions and capabilities

Sessions are durable operational records, not autonomous agent executions. Supported registry types are `triage`, `investigation`, `rca`, `resolution`, `communication`, and `website_monitoring`.

Each session has a validated lifecycle (`created`, `running`, `paused`, `stopped`, `completed`, or `failed`), an optional incident association, append-only logs, and a report with duration and log counts. A session record does not itself launch an agent process or grant it tools. The capability registry describes available agent types/capabilities and can validate declared permissions; it is not an execution runtime.

## Incident management and website monitoring

### Incidents

The incident API accepts title, source, severity, priority, optional service, description, fingerprint, and idempotency key. Duplicate detection is team-scoped. Incident lifecycle changes are validated and written with event history. SQLite commits the incident and its graph outbox work together.

Lifecycle states are `detected`, `acknowledged`, `investigating`, `identified`, `awaiting_approval`, `resolving`, `resolved`, and `failed`, with allowed transitions enforced by the API. Incident event history is retained in SQLite.

### Website monitoring

Teams can register HTTP/HTTPS URLs, configure intervals/timeouts and expected response behavior, enable or disable checks, and view check history and status. A background scheduler performs bounded concurrent checks. Website failures/recovery can connect to the incident lifecycle and notifications. URL validation rejects unsafe destinations, checks DNS results, pins connections to validated addresses, revalidates redirects, and bounds response size and redirect count.

There is no general host, cloud-resource, log-stream, or metric-threshold collector. Integrations that need to submit alerts must use the authenticated incident API.

## AI-powered investigation

The backend calls the OpenRouter-compatible chat completions API. `OPENROUTER_MODEL` is configurable; `.env.example` defaults to `openrouter/free`. A free model such as `nvidia/nemotron-3.5-lightning:free` can be selected in deployment configuration. OpenRouter availability and free-model routing can vary.

The AI Assistant supports:

- General advisory chat, optionally including context for one incident.
- Structured incident investigation with a summary, confirmed facts, root-cause hypotheses, supporting evidence, investigation steps, recovery recommendations, confidence, and limitations.
- Exact evidence IDs for each structured finding, validated against the records actually included in that request.
- Strict schema validation, JSON/code-fence parsing, and one bounded retry for malformed, schema-invalid, or ungrounded output.

Context is read-only and bounded: the incident, related service, recent incident events and alerts, linked sessions/logs, and websites only when an incident event explicitly contains a matching website ID. Unrelated records are excluded. The graph is not queried. Evidence and conversation content are treated as untrusted data. Provider failures return sanitized errors; provider keys stay on the backend.

**Demo investigation:** `Test Database Connection Failure` was a manually created dashboard-verification incident, not a real database outage. In the successful investigation verification, the AI cited the incident, event, session, and session-log evidence it received and did not invent a database failure cause. Its findings were advisory and did not change incident or session state.

Recovery recommendations are text for human review. The AI has no recovery executor, and neither approvals nor MCP calls execute recovery.

## Team collaboration and governance

Authentication uses bcrypt password hashes and HS256 bearer access tokens. The first account bootstraps the initial owner; later users join through expiring invitation tokens, which an authorized team member must deliver manually. The API supports team creation, membership/role management, invitations, and ownership transfer.

| Role | Summary |
|---|---|
| Owner | Team administration, operational access, approval review, reports, and audit. |
| Admin | Member administration, operational access, approval review, reports, and audit. |
| Operator | Operational writes, approval requests, and permitted reports. |
| Viewer | Read-only operational access and reports. |

Requests carry the selected team in `X-IncidentForce-Team`. Backend authorization and query scoping enforce current membership. Notifications are in-app and team-linked notifications are filtered by current membership. Audit records are append-only through the application API.

Approval records capture a request and a human decision. Approving a request does not invoke a session action, change an incident, or run recovery. Invitations are not delivered by email/SMS, and notifications are not pushed through external delivery services.

## Reports and observability

- The operations report aggregates incident, session, website/check, and approval information from SQLite and supports JSON/CSV export.
- Session reports summarize lifecycle duration and recorded logs.
- Audit history records supported authentication, team, incident, session, website, approval, and report events.
- In-app notifications cover supported incident, session, monitoring, membership, and approval events.
- `GET /health` reports application health and Relate synchronization state; it is not a complete external-provider readiness check.

## API reference

The interactive OpenAPI page is available at `/docs` when the backend is running. Main route groups include:

| Route group | Examples |
|---|---|
| Health | `GET /health` |
| Auth and teams | `/api/v1/auth/*`, `/api/v1/teams/*` |
| Incidents | `POST|GET /api/v1/incidents`, `GET /{id}`, `GET /{id}/events`, `PATCH /{id}/status` |
| Sessions | `POST|GET /api/v1/sessions`, lifecycle actions, logs, and reports |
| Websites | CRUD under `/api/v1/websites`, manual check, status, and check history |
| Capabilities | `/api/v1/capabilities` and `/api/v1/capabilities/agents` |
| AI | `POST /api/v1/ai/chat`, `POST /api/v1/ai/incidents/{id}/investigate` |
| Governance | Team approvals, operations reports, audit, and `/api/v1/notifications` |

## CLI and MCP

Both interfaces use the existing HTTP API client and respect the backend’s authentication and team access controls. Set `INCIDENTFORCE_API_URL`, `INCIDENTFORCE_API_TOKEN`, and `INCIDENTFORCE_TEAM_ID` for protected operations; set `INCIDENTFORCE_TIMEOUT` to override the default timeout.

CLI examples:

```powershell
incidentforce health
incidentforce --json incidents list --limit 25 --severity high
incidentforce sessions logs <session-id> --limit 50
incidentforce ai chat --message "Summarize the evidence" --incident-id <incident-id>
incidentforce ai investigate <incident-id>
```

The MCP server runs over local stdio and exposes 17 typed tools: health; incident list/detail/events; session list/detail/logs/report; website list/detail/check history; capability list/detail; agent-type list/detail; and advisory AI chat/investigation. It has no incident/session/website mutation, shell, SQL, filesystem, arbitrary URL-fetch, graph-query, or recovery-execution tools. AI tools make provider requests but remain advisory.

Configure an MCP host to launch `incidentforce-mcp` as a local subprocess. Do not expose it as an unauthenticated network service. See [backend/M8_REPORT.md](backend/M8_REPORT.md) for command options and tool/API mappings.

## Screenshots

No application screenshots are currently included in the repository. These are placeholders; add real captures here after taking them from a running build. No sample or mock UI is presented as a screenshot.

### Overview dashboard

> Screenshot placeholder — add a capture of the live operations overview.

### Incident management

> Screenshot placeholder — add the live incident queue and an incident detail view.

### Agent sessions

> Screenshot placeholder — add the session list and a session lifecycle/report view.

### Website monitoring

> Screenshot placeholder — add registered websites and recorded check history.

### Graph Explorer

> Screenshot placeholder — capture the current honest unavailable/read-API state.

### AI investigation

> Screenshot placeholder — add a successful evidence-grounded investigation and its limitations.

### Approval inbox

> Screenshot placeholder — add a pending request and its human decision controls.

### Reports and audit

> Screenshot placeholder — add an operational summary and audit activity view.

### Team collaboration

> Screenshot placeholder — add team membership, roles, and invitation controls.

## Technology stack

| Component | Technology |
|---|---|
| Runtime | Python 3.11+ |
| API | FastAPI 0.115, Uvicorn |
| Data access and migrations | SQLAlchemy 2.0, Alembic, SQLite |
| Graph projection | `relate-db` Python SDK 1.5.0 |
| Authentication | PyJWT, bcrypt, Pydantic 2.12+ |
| AI provider | OpenRouter-compatible Chat Completions API; model selected by configuration |
| Frontend | React 19, TypeScript 7, Vite 8 |
| CLI and agent protocol | Typer and MCP Python SDK 2.3.0 |

See `backend/requirements.txt`, `pyproject.toml`, and `frontend/package.json` for version constraints and lockfiles.

## Testing and verification

Automated verification in the project environment:

- `python -m pytest backend/tests/test_ai.py -q` — **36 passed**.
- `python -m pytest backend/tests -q` — **328 passed**, 11 existing warnings.
- `npx tsc -b` — passed with no TypeScript errors.
- `npm run build` — passed; Vite transformed 2,245 modules.
- `git diff --check` — passed.

HTTP integration verification exercised backend health, registration/login, team-scoped requests, incidents/events, sessions/logs/reports, website listing, approvals, operations reports, audit, notifications, and CORS. The Vite development server served the app shell and registered SPA paths. This was an HTTP integration check, not a full browser-driven visual or browser-console pass. A live synthetic-context request to the configured free OpenRouter model was inspected for structured JSON shape without printing provider content or secrets. The demo investigation described above was separately verified as a successful advisory investigation.

Existing test warnings include Starlette/AnyIO deprecations, SQLAlchemy identity-conflict warnings in constraint tests, and Alembic `path_separator` deprecations. The tests mock external provider HTTP where appropriate; model availability, quota, and third-party uptime are not guaranteed by the test suite.

## Security and limitations

- Set a private `INCIDENTFORCE_SECRET_KEY` of at least 32 characters. Keep `.env` out of Git and never place backend secrets in `VITE_*` variables.
- Team authorization is enforced at the API layer. Notifications and operational records are scoped by current team membership.
- Passwords are bcrypt-hashed; unknown-account logins use dummy hash verification. **Application-level login throttling is not implemented. Configure edge-level rate limiting before public exposure**, shared across backend workers.
- JWTs expire and logout revocation is stored in SQLite. Revocation rows are not currently pruned. Browser access tokens are held in `sessionStorage`; same-origin script access remains a security consideration.
- No MFA, external identity federation, password reset, invitation email delivery, or external notification delivery is implemented.
- The graph is a write projection without an app-facing graph query/export API. Agent sessions are lifecycle records, not autonomous task execution.
- Approval decisions are records only. Recovery execution remains outside the application.
- Website monitoring is limited to explicitly registered URL checks. Do not treat it as a general infrastructure monitoring integration.
- Run a single backend worker for each embedded Relate store. Keep both SQLite and Relate data on persistent storage and back them up together; test restores before relying on them.
- OpenRouter needs network access and a configured provider key. Free model routing and availability can change. No live-provider availability guarantee is made.

**Release recommendation:** suitable for a hackathon demo with the limitations above. Complete deployment-specific startup, backup/restore, HTTPS, ingress, and edge rate-limit checks before public production use.

## Local development setup (Windows PowerShell)

From a fresh checkout:

```powershell
git clone https://github.com/AbarnaaSree/IncidentForce.git
Set-Location IncidentForce
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend/requirements.txt
python -m pip install -e .
Copy-Item .env.example .env
```

Edit `.env` and set a private signing key. Generate one with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set the optional OpenRouter key on the backend only if you want to use AI chat/investigation. The checked-in `.env.example` uses placeholders, not working credentials.

Start the backend from the repository root. Startup applies Alembic migrations before serving:

```powershell
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1 --env-file .env
```

If you need to run migrations explicitly before startup:

```powershell
python -c "from dotenv import load_dotenv; load_dotenv(); from backend.app.migrations import upgrade_database; upgrade_database()"
```

The first owner can then be registered at the sign-in screen while the database has no users. Backend health is at `http://127.0.0.1:8000/health`; interactive API docs are at `http://127.0.0.1:8000/docs`.

In another PowerShell window:

```powershell
Set-Location IncidentForce\frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173`. The Vite development server proxies `/api` and `/health` to the local backend. To build static frontend assets, run `npx tsc -b` and `npm run build` from `frontend`; output is written to `frontend/dist`.

## Environment configuration

| Variable | Required? | Default / use |
|---|---|---|
| `INCIDENTFORCE_SECRET_KEY` | Yes for authentication | Private HS256 signing secret, minimum 32 characters. |
| `SQLITE_DB_PATH` | No | `./data/incidentforce.db`; persistent operational SQLite database. |
| `INCIDENTFORCE_RELATE_STORE` | No | `./data/incidentforce.rl`; persistent graph store. Legacy `RELATE_STORE_PATH` is also accepted. |
| `INCIDENTFORCE_ACCESS_TOKEN_MINUTES` | No | `480`; valid range 5–1440. |
| `INCIDENTFORCE_CORS_ORIGINS` | No | Local Vite origins; set exact comma-separated origins for cross-origin hosting. `*` is rejected. |
| `OPENROUTER_API_KEY` | No | Backend-only credential; required only when calling AI endpoints. |
| `OPENROUTER_MODEL` | No | `openrouter/free`; select the model/route used by OpenRouter. |
| `OPENROUTER_BASE_URL` | No | `https://openrouter.ai/api/v1`. |
| `OPENROUTER_TIMEOUT` | No | `30` seconds; accepted values range from 1 to 180 seconds. |
| `INCIDENTFORCE_API_URL` | No | `http://localhost:8000`; CLI/MCP backend origin. |
| `INCIDENTFORCE_TIMEOUT` | No | `20` seconds; CLI/MCP HTTP timeout. |
| `INCIDENTFORCE_API_TOKEN` | For protected CLI/MCP calls | Bearer token for an existing account. Keep it private. |
| `INCIDENTFORCE_TEAM_ID` | For team-scoped CLI/MCP calls | Team ID the authenticated user belongs to. |

`.env.example` lists these values with placeholders and safe local defaults. Never commit `.env` or expose backend credentials through frontend build variables.

## Repository structure

```text
backend/
  app/
    api/                 FastAPI routes: auth, incidents, sessions, websites, AI, governance
    graph/               Relate client, repository, and writer manager
    services/             Ingestion, authorization, monitoring, AI, sessions, graph outbox
    alembic/              Migration environment and revisions
  incidentforce/          Shared HTTP client, CLI, and stdio MCP tools
  tests/                  Backend unit and API regression tests
  M5_REPORT.md … M10_REPORT.md
frontend/
  src/api/                Typed HTTP API client
  src/components/         Shared UI components
  src/pages/              Workspace and authentication routes
M1_RELATE_REPORT.md
M2_REPORT.md
M3_REPORT.md
M6_REPORT.md
pyproject.toml             Editable package and CLI/MCP entry points
```

## Deployment considerations

The repository does not include Docker configuration. A single-process host deployment is the minimal supported shape for the embedded Relate writer. Set production database/store paths on persistent restricted storage; configure exact CORS origins or same-origin reverse proxying; terminate HTTPS at a trusted ingress; and apply shared edge rate limits to login, registration/bootstrap, and invitation acceptance.

The application runs migrations at startup. Back up the SQLite database and Relate store together before upgrades, stop cleanly for consistent backups, and test restore procedures. The public `/health` route is a basic service signal, not a full provider readiness check. Read [backend/M10_REPORT.md](backend/M10_REPORT.md) before deployment for the detailed security and operations review.

## Future roadmap

These are potential follow-ups, not current capabilities:

- Dedicated service accounts and credentials for monitoring-system ingestion.
- Additional observability integrations and richer incident evidence connectors.
- A permission-checked, read-only graph query API and graph-backed investigation context.
- Agent execution workers with explicit capability enforcement and lifecycle integration.
- Human-approved recovery orchestration, with a separate audited execution service.
- Application-level rate limiting, MFA/federation, and account recovery flows.
- Automated invitation and notification delivery.
- Browser-driven end-to-end and responsive visual test coverage.

## License and acknowledgements

No root `LICENSE` file is present in this checkout, so this repository does not currently declare a project license. Confirm licensing before redistributing or reusing the project. IncidentForce uses Relate, OpenRouter-compatible APIs, and the listed Python/JavaScript dependencies; see their respective project terms.
