# IncidentForce — Development Roadmap

**Version:** 1.0 (MVP / Hackathon)
**Status:** M1, M2, M3 Complete — M4+ Planned

---

## Roadmap Philosophy

Prioritize a **functional end-to-end incident workflow** over many incomplete features. Each milestone is testable and ends with a git checkpoint. The MVP scenario (Payment Service DB failure → five agents → Relate graph → human approval → incident report) must be demonstrable by the final milestone.

**M1, M2, M3 are complete and verified** (122/122 backend tests passing). The foundation is implemented and verified through automated tests. Production hardening and deployment remain part of M10. M4–M10 build on this foundation, progressing through the Agent Capability Registry, Website Monitoring Agent, dashboard redesign, AI integration, CLI/MCP integration, team collaboration, and final deployment.

---

## Milestone M1 — Relate Integration (COMPLETE)

**Objective:** Set up repository structure, configure tooling, and validate Relate connectivity/persistence using the official `relate-db` SDK (the highest-risk dependency, now verified).

**Features:**
- Git repo initialized with folder structure (see below).
- `PROJECT_SPEC.md`, `ARCHITECTURE.md`, `GRAPH_SCHEMA.md`, `AGENT_DESIGN.md`, `DEVELOPMENT_ROADMAP.md`, `TECHNICAL_DECISIONS.md` in place.
- Python environment + FastAPI skeleton (no business logic yet).
- Relate spike using `relate-db`: `pip install relate-db` (declared, not installed yet); `import relate`; `relate.connect("./test.rl")`; `db.execute()` create node + edge + read back; close process; reopen; verify persistence. Also verify `storage locked` behavior on second writer.
- `.gitignore`, `requirements.txt` (pinned, not yet installed), `README.md`.

**Files/Modules Expected:**
- `backend/app/main.py` (FastAPI health endpoint only)
- `backend/tests/`
- `frontend/` (Vite + React + TS scaffold, no pages yet)
- `scripts/relate_persistence_test.py` — real persistence test (create → close → reopen → verify)

**Dependencies:**
- Python 3.11+, FastAPI, uvicorn, pytest, python-dotenv.
- `relate-db` (declared in requirements.txt; installed during M1 spike).
- Node.js, Vite, React, TypeScript.

**Tests & Acceptance Criteria:**
- `GET /health` returns 200.
- Relate persistence test passes: create node + edge → close process → reopen store → read same node/edge (persistence proven).
- Second concurrent writer attempt returns `storage locked` (verified single-writer behavior).
- `pytest` collects and passes.

**Risks:**
- Relate single-writer constraint misunderstood → spike verifies actual behavior; adapter designed around it.
- OpenRouter free model rate limits during demo.

**Git Checkpoint:** `m1-scaffold-and-relate-spike` — tagged, green CI.

---

## Milestone M2 — SQLite Application Layer & Ingestion

**Objective:** Implement operational persistence (SQLite) and incident ingestion/detection with duplicate detection.

**Features:**
- SQLite schema: services, incidents, alerts, incident_events, graph_sync_outbox, and idempotency_keys.
- FastAPI endpoints: `POST /incidents`, `GET /incidents`, `GET /incidents/{id}`.
- Incident fingerprint/hash for duplicate detection.
- Simulated incident source (Payment Service DB failure event) creates an incident.
- Audit logging middleware.

**Files/Modules Expected:**
- `backend/app/database.py` (SQLite connection/session)
- `backend/app/models.py` (SQLAlchemy or raw SQL models)
- `backend/app/api/incidents.py`
- `backend/app/services/ingestion.py`
- `backend/app/services/audit.py`
- `backend/tests/test_ingestion.py`

**Dependencies:** M1 complete. SQLAlchemy (or sqlite3), Pydantic.

**Tests & Acceptance Criteria:**
- POST /incidents creates record; duplicate fingerprint returns existing incident (no duplicate).
- GET /incidents lists incidents with status/severity.
- Audit log entry created on incident creation.
- Pytest: 80%+ coverage on ingestion + duplicate detection.

**Risks:** SQLite concurrency under async FastAPI — use a single connection with a lock or aiosqlite.

**Git Checkpoint:** `m2-sqlite-ingestion` — tagged, green CI.

---

## Milestone M3 — Agent Session Management (COMPLETE)

**Objective:** Implement generic session lifecycle management for all IncidentForce agents with validated transitions, append-only logs, and reporting.

**Features:**
- Generic `AgentSession` and `AgentSessionLog` SQLAlchemy models with cascade configuration.
- Validated state machine: `created → running → paused ↔ running → stopped | completed | failed` with terminal state protection.
- Five supported agent types: `triage`, `investigation`, `rca`, `resolution`, `communication` — validated on creation.
- FastAPI endpoints (11 routes): session creation, listing, retrieval, 6 lifecycle transitions (start, pause, resume, stop, complete, fail), session logs, and report generation.
- Append-only `AgentSessionLog` entries with actor attribution stored in `log_metadata` (no schema migration required).
- Session reports with timezone-safe duration calculation, log count, and typed `AgentSessionLogRead` event history.
- Failure transition validation occurs **before** modifying `error_message` — invalid transitions leave no partial state.
- SQLite-only persistence (M3 does not create a separate Relate connection, graph writer, or independent graph sync).

**Files/Modules Implemented:**
- `backend/app/models.py` — Added `AgentSession`, `AgentSessionLog`, `VALID_SESSION_STATUSES`, `SESSION_TRANSITIONS`, `TERMINAL_STATUSES`.
- `backend/app/schemas.py` — Added `AgentSessionBase`, `AgentSessionCreate`, `AgentSessionRead`, `AgentSessionLogRead`, `AgentSessionReport`, `AGENT_TYPES`, `VALID_SESSION_STATUSES`.
- `backend/app/services/session_service.py` — Core service: `create_session`, `get_session`, `list_sessions`, `start_session`, `pause_session`, `resume_session`, `stop_session`, `complete_session`, `fail_session`, `get_session_logs`, `get_session_report`, internal helpers (`_validate_transition`, `_transition_session`, `_add_log`, `_get_session_or_raise`).
- `backend/app/api/sessions.py` — 11 FastAPI routes with `ErrorResponse` mapping.
- `backend/tests/test_sessions.py` — 58 tests: model, service lifecycle, list/report, API, plus new targeted test classes for timezone-safe duration, failure transition validation, agent type validation, actor attribution, log retention, typed responses, report schema, existing lifecycle behavior.
- `backend/app/main.py` — Updated lifespan docstring and session router inclusion.
- `M3_REPORT.md` — Detailed milestone completion report.

**Dependencies:** M2 complete.

**Tests & Acceptance Criteria:**
- All 58 session tests pass.
- All 122 total backend tests pass (M1 + M2 + M3).
- Session lifecycle transitions validated; terminal states protected.
- Agent type validation rejects unsupported types.
- Failure transition validates before modifying state.
- Actor attribution persisted in log metadata.
- Logs append-only throughout session lifecycle.
- API responses use typed `AgentSessionLogRead` schema.
- Report schema uses `default_factory=list` for event_history.
- No separate Relate connection or graph writer created.

**Git Checkpoint:** `m3-agent-session-management` — tagged, green CI.

---
## Milestone M4 — Agent Capability Registry

**Objective:** Build a registry for defining, discovering, and managing agent capabilities.

**Features:**
- Declarative agent capability definitions.
- Input/output schemas and execution contracts.
- Required permissions and capability discovery.
- Registry validation and agent registration.

**Dependencies:** M3 complete.

**Git Checkpoint:** `m4-agent-capability-registry`

---

## Milestone M5 — Website Monitoring Agent

**Objective:** Build an agent that monitors websites and detects availability or performance issues.

**Features:**
- Website availability monitoring.
- HTTP status and response-time checks.
- Failure detection and incident creation.
- Monitoring history and evidence collection.
- Integration with Agent Session Management.

**Dependencies:** M4 complete.

**Git Checkpoint:** `m5-website-monitoring-agent`

---

## Milestone M6 — Dashboard Redesign around Agents and Sessions

**Objective:** Redesign the dashboard around agents, their sessions, and operational activity.

**Features:**
- Agent overview and status.
- Session creation and lifecycle controls.
- Session logs and reports.
- Monitoring and incident visibility.
- Agent and session activity history.

**Dependencies:** M5 complete.

**Git Checkpoint:** `m6-dashboard-redesign`

---

## Milestone M7 — OpenRouter AI Integration

**Objective:** Integrate OpenRouter to provide AI-powered assistance and contextual reasoning.

**Features:**
- OpenRouter API integration.
- Configurable model selection.
- AI assistant interface.
- Contextual incident and agent assistance.
- Error handling and usage limits.

**Dependencies:** M6 complete.

**Git Checkpoint:** `m7-openrouter-ai`

---

## Milestone M8 — CLI and MCP Integration

**Objective:** Enable external tools and users to interact with IncidentForce through CLI and MCP.

**Features:**
- Command-line interface.
- MCP server integration.
- Agent and session operations through supported tools.
- Incident and monitoring information access.

**Dependencies:** M7 complete.

**Git Checkpoint:** `m8-cli-mcp-integration`

---

## Milestone M9 — Team Collaboration, Permissions, Reports and Notifications

**Objective:** Support collaborative incident response with access control and operational visibility.

**Features:**
- Multiple users and team collaboration.
- Role-based permissions.
- Approval and access controls.
- Reports and incident history.
- Notifications and activity tracking.

**Dependencies:** M8 complete.

**Git Checkpoint:** `m9-team-collaboration`

---

## Milestone M10 — Final Testing, Security and Deployment

**Objective:** Complete testing, security hardening, and deployment preparation.

**Features:**
- End-to-end testing.
- Reliability and performance improvements.
- Security hardening.
- Error handling and recovery verification.
- Deployment configuration.
- Final documentation and demo preparation.

**Dependencies:** M9 complete.

**Git Checkpoint:** `m10-final-deployment`
---

## Git Strategy

- `main` branch: protected; all milestones merged via PR.
- Each milestone: feature branch `m<N>-<name>` → PR → tag `m<N>-<name>`.
- Tags mark shippable, green-CI checkpoints for rollback/demo purposes.
