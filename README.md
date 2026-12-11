# IncidentForce

**Graph-Powered Autonomous AI Incident Response Platform** — Hackathon MVP

---

## 1. Overview

IncidentForce is a graph-powered autonomous AI incident response platform that detects, investigates, understands, and helps resolve IT incidents using multiple specialized AI agents.

The central concept is that multiple AI agents collaborate through **shared, persistent graph memory powered by Relate**. Every agent can access relevant incident context, service dependencies, historical incidents, investigation evidence, previous resolutions, and lessons learned.

IncidentForce behaves like an intelligent incident response team — not a basic chatbot, monitoring dashboard, or collection of independent agents.

---

## 2. Problem Statement

Modern incident response is fragmented. Teams juggle alerts from monitoring tools, logs from multiple services, deployment histories, and tribal knowledge stored in wikis or ticket comments. When an incident strikes, responders must manually correlate signals across disconnected systems, often repeating past mistakes because previous incident context is hard to find.

IncidentForce solves this by:

- **Persisting all incident knowledge in a connected graph** (Relate) that survives application restarts and is inspectable by judges/evaluators.
- **Letting five specialized AI agents collaborate** through shared graph memory rather than operating as independent chatbots.
- **Requiring explicit human approval** before any sensitive recovery action.
- **Demonstrating a complete end-to-end incident workflow** in a simulated e-commerce environment.

---

## 3. Solution & Key Features

### Planned Capabilities (MVP Roadmap)

| Feature | Description | Status |
|---|---|---|
| Incident ingestion & detection | Accept simulated alerts/events; create incident records with duplicate detection. | **Implemented (M2)** |
| Agent Session Management | Generic session lifecycle for all agents (triage, investigation, RCA, resolution, communication). Validated transitions, append-only logs, reports, actor attribution. | **Implemented (M3)** |
| Triage Agent | Classify incident, set severity/priority, identify affected services. | Planned |
| Investigation Agent | Gather logs/metrics/alerts/deployments; build evidence timeline. | Planned |
| Root Cause Analysis Agent | Correlate evidence + graph relationships; identify likely root cause with confidence. | Planned |
| Resolution Agent | Recommend and execute safe recovery actions with approval gates. | Planned |
| Human approval gate | Require explicit approval before sensitive recovery actions. | Planned |
| Communication Agent | Generate summaries, status updates, technical reports. | Planned |
| Relate Graph Memory | Persistent, connected graph of incidents, services, deployments, evidence, root causes, resolutions, lessons. | **Implemented (M1)** |
| Dedicated graph-writer thread | Serialized background thread owning the single thread-bound Relate connection; API threads submit graph-sync work via a queue/Future, avoiding WrongThread. | **Implemented (M2)** |
| SQLite Application DB | Structured incident records, services, alerts, incident events, GraphSyncOutbox, idempotency keys, and agent sessions.| **Implemented (M2)** |
| FastAPI API endpoints | POST/GET/PATCH incident endpoints with lifecycle transitions and duplicate detection (201/200 semantics). | **Implemented (M2)** |
| Session API endpoints | POST/GET session lifecycle, logs, and report endpoints with validated transitions. | **Implemented (M3)** |
| OpenRouter AI assistant | Advisory chat and evidence-grounded incident investigation via OpenRouter. | **Implemented (M7)** |
| Frontend dashboard | React + TypeScript + Vite operations UI for incidents, sessions, and website monitoring. | **Implemented (M6)** |
| Knowledge accumulation | Lessons learned and resolutions stored in Relate across incidents. | Planned (M7) |

### Implemented Today

- **M1 — Relate graph memory integration** using the official `relate-db` Python SDK (v1.5.0).
  - Persistent graph store (`./data/incidentforce.rl`) that survives application restarts.
  - Node and relationship creation via Cypher 25 (`CREATE`, `MERGE`).
  - Graph querying and traversal (e.g., Incident → AFFECTS → Service, Evidence → SUPPORTS → Incident).
  - Idempotent writes using `MERGE` (no duplicate entities on re-ingestion).
  - Independent graph inspection via the Python API (`inspect_graph.py`).
  - **7/7 pytest tests passing** (`test_relate_connection.py`, `test_relate_persistence.py`).
- **M2 — SQLite application layer & incident ingestion.**
  - SQLite application DB: incidents, services, incident events, GraphSyncOutbox, idempotency keys.
  - FastAPI API endpoints: `POST /api/v1/incidents`, `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}`, `GET /api/v1/incidents/{id}/events`, `PATCH /api/v1/incidents/{id}/status`.
  - Incident fingerprinting and duplicate detection (new incident → `201`; duplicate → `200` returning the existing incident).
  - Lifecycle status transitions with validation (`detected → acknowledged → investigating → identified → awaiting_approval → resolving → resolved`).
  - Audit logging of incident creation and status changes.
  - GraphSyncOutbox for reliable SQLite → Relate synchronization (create_node, create_edge, create_alert).
  - Dedicated graph-writer thread owning the single thread-bound Relate connection; API threads submit graph-sync work via a queue/Future, avoiding WrongThread errors.
  - FastAPI lifespan starts/stops the graph writer and recovers pending outbox events on startup.
  - **64/64 pytest tests passing** (M1 + M2).
  - MVP scenario script: `python backend/scripts/run_mvp_scenario.py` — all 13 steps pass.
- **M3 — Agent Session Management.**
  - Generic session lifecycle for all five agent types (triage, investigation, RCA, resolution, communication).
  - Validated state machine: `created → running → paused/resume → stopped/completed/failed` with terminal state protection.
  - FastAPI endpoints: `POST /api/v1/sessions`, `GET /api/v1/sessions`, `GET /api/v1/sessions/{id}`, `POST /api/v1/sessions/{id}/start|pause|resume|stop|complete|fail`, `GET /api/v1/sessions/{id}/logs`, `GET /api/v1/sessions/{id}/report`.
  - Append-only session logs with actor attribution stored in `log_metadata`.
  - Session reports with timezone-safe duration calculation, log count, and typed event history.
  - Agent type validation against supported types.
  - Failure transition validation before modifying session state.
  - SQLite-only persistence (no separate Relate connection or graph writer).
  - **58/58 dedicated session tests passing** (34 original + 24 new targeted tests).
  - **122/122 total backend tests passing** (M1 + M2 + M3).

### Not Yet Implemented

The following capabilities are planned and have not yet been implemented:

- Specialized AI agent execution (Triage, Investigation, RCA, Resolution, Communication).
- Specialized AI agent execution beyond the existing session lifecycle.
- End-to-end deployment and production hardening.

The M6 frontend includes the dashboard, incident and session operations, website monitoring controls, report views, and honest unavailable states where APIs are not exposed. See `M6_REPORT.md` for implementation details and verification limits.

### M7 — AI Assistant

The backend exposes `POST /api/v1/ai/chat` for advisory incident-response questions and `POST /api/v1/ai/incidents/{incident_id}/investigate` for structured, evidence-referenced analysis. Incident investigations use bounded SQLite records for events, alerts, related sessions/logs, and websites only when an event payload contains an explicit website ID. The AI cannot modify incident/session/website data or execute recovery. Graph context is not queried because no graph query API is exposed. See `backend/M7_REPORT.md` for contracts, safety behavior, and test coverage.

### M8 — CLI and MCP interfaces

M8 provides a Python `incidentforce` command and a local stdio `incidentforce-mcp` server. Both use the same `httpx` client to read existing IncidentForce API resources and call the M7 advisory AI endpoints. They do not connect to SQLite or Relate directly. MCP exposes read tools plus advisory AI chat/investigation; it has no session lifecycle, incident status, website mutation/check, shell, SQL, filesystem, or recovery tools.

Install the project interfaces from the repository root after installing the Python dependencies:

```powershell
python -m pip install -r backend/requirements.txt
python -m pip install -e .
incidentforce --help
incidentforce-mcp
```

Configure `INCIDENTFORCE_API_URL` (default `http://localhost:8000`) and optional `INCIDENTFORCE_TIMEOUT` (default 20 seconds, maximum 300). The CLI also accepts global `--api-url`, `--timeout`, and `--json` options. After M9, set `INCIDENTFORCE_API_TOKEN` and `INCIDENTFORCE_TEAM_ID` for authenticated operations. Set environment variables in the shell or MCP client; `.env.example` lists the names.

Examples:

```powershell
incidentforce health
incidentforce --json incidents list --limit 25 --severity high
incidentforce sessions logs <session-id> --limit 50
incidentforce ai chat --message "Summarize the evidence" --incident-id <incident-id>
incidentforce ai investigate <incident-id>
```

For MCP clients, configure the installed entry point as a stdio subprocess. Use the absolute path to the executable in the active environment when it is not on `PATH`:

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

The MCP server provides health, incident/event, session/log/report, website/check-history, capability/agent-type, AI chat, and AI investigation tools. Its outputs are bounded. AI results are advisory and do not perform recovery. MCP remains read-only and advisory. See [backend/M8_REPORT.md](backend/M8_REPORT.md) for the complete command/tool list, API mappings, security limits, and verification results.

### M9 — Authentication and team governance

The backend now supports first-owner bootstrap, sign-in, expiring bearer tokens, logout revocation, team membership and role management, team-scoped incidents/sessions/websites, approval requests, reports, in-app notifications, and append-only audit records. Existing SQLite data is retained by the additive Alembic migration; unassigned legacy incidents, sessions, and websites are associated with the first owner’s workspace on bootstrap. Relate remains on its existing outbox and dedicated graph-writer architecture.

Set `INCIDENTFORCE_SECRET_KEY` to a random secret of at least 32 characters before starting the service. The application starts without it, but authentication endpoints return a configuration error. `INCIDENTFORCE_ACCESS_TOKEN_MINUTES` defaults to 480 and accepts 5–1440 minutes. Open account creation is limited to the initial owner; subsequent accounts join through a one-time, seven-day team invitation. Invitation tokens are returned to the authorized inviter for manual delivery; no email/SMS/push delivery is implemented.

Roles: Owner can manage the team and review approvals; Admin can manage members and operational resources; Operator can manage permitted operational resources and request approvals; Viewer is read-only with report access. Backend checks enforce team membership and role permissions. Select a team with the `X-IncidentForce-Team` request header. For CLI and MCP, configure `INCIDENTFORCE_API_TOKEN` and `INCIDENTFORCE_TEAM_ID`; MCP still exposes no write or recovery tools.

Example API flow:

```text
POST /api/v1/auth/register                 # first owner only
POST /api/v1/auth/login
GET  /api/v1/auth/me
POST /api/v1/teams/{team_id}/invitations   # manual one-time invite token
POST /api/v1/auth/accept-invitation
POST /api/v1/teams/{team_id}/approvals
POST /api/v1/teams/{team_id}/approvals/{approval_id}/decision
GET  /api/v1/teams/{team_id}/reports/operations?export=json|csv
GET  /api/v1/teams/{team_id}/audit
GET  /api/v1/notifications
```

Approval only records a human decision; it does not execute recovery. Reports aggregate current SQLite records. Notifications are stored in SQLite and delivered in-app only. M9 does not add MFA, external identity federation, email delivery, per-user rate limiting, or production secret provisioning. Before deployment, set a strong private signing secret, keep the API behind a trusted network/authenticated ingress, and rotate secrets through deployment configuration. See [backend/M9_REPORT.md](backend/M9_REPORT.md) for implementation details and verified checks.

---

## 4. Why Relate?

Relate is an embedded Cypher graph database (relatedb.ai, v1.5.0) written in Rust with a Python binding distributed as the `relate-db` PyPI package. It is **mandatory core technology** for IncidentForce, not an optional integration.

### Role as Persistent Shared Graph Memory

Relate serves as the shared, durable knowledge layer that all AI agents read from and write to:

- **Incident investigation:** Start at an `Incident` node → traverse `HAS_EVIDENCE` to `Evidence` nodes → `COLLECTED_BY` to agents → build a timeline.
- **Service dependency traversal:** Start at a `Service` → traverse `DEPENDS_ON` transitively to find blast radius (e.g., Orders → Payment → DB).
- **Historical incident retrieval:** Traverse `SIMILAR_TO` to prior incidents → `RESOLVES` to prior `Resolution` nodes for reuse.
- **Root cause correlation:** Traverse `SUPPORTS`/`INDICATES` from `Evidence` to `Root Cause` → `IDENTIFIED_BY` agent → confidence scoring.
- **Resolution recommendations:** Traverse from current incident → similar prior incidents → executed resolutions.
- **Knowledge accumulation:** After each incident, write a `Lesson` node with `LEARNED_FROM` → future incidents traverse lessons via `APPLIES_TO` to involved services.

### Persistence & Inspectability

- A store is a single `.rl` file, a directory, or `:memory:` (in-memory only).
- Durability uses a fsync'd write-ahead log (WAL) plus Parquet checkpoints; default mode `full` acknowledges a commit only after the WAL is synced.
- The graph survives application restarts when opened against a `.rl` file or directory.
- Judges can inspect the stored graph **independently of the application** via the Python API or the `relate` CLI.

### Concurrency Model (Important)

Relate enforces **one writer per process per store**. A second process attempting to write to the same store fails with `storage locked` (exit code 5). The Python connection is thread-bound (`WrongThread` if used from another thread). Write-write conflicts are retryable but Relate does **not** auto-retry — the client must retry.

**Design implication:** IncidentForce runs as a single FastAPI process that is the sole writer to Relate. All agent graph writes are serialized through a single `RelateRepository` connection. SQLite handles task ownership, locking, and coordination — Relate persists knowledge; it is not a coordination layer.

---

## 5. Architecture Overview

```mermaid
flowchart TD
    subgraph External["External / Simulated Sources"]
        SIM[Simulated Monitoring / Alerts]
        DEPLOY[Simulated Deployment Pipeline]
        USER[(Human Operator)]
    end

    subgraph Frontend["Frontend — React + TS + Vite (Planned)"]
        DASH[Incident Dashboard]
        GRAPH_VIEW[Graph Knowledge Visualization]
        APPROVAL_UI[Human Approval Interface]
        REPORT_VIEW[Incident Reports]
    end

    subgraph API["Backend — FastAPI (Python)"]
        INGEST[Incident Ingestion & Detection]
        ORCH[Agent Orchestrator]
        AUTH[Auth & API Gateway]
        AUDIT[Audit Log]
    end

    subgraph Agents["Specialized AI Agents (Planned)"]
        TRIAGE[Triage Agent]
        INVEST[Investigation Agent]
        RCA[Root Cause Analysis Agent]
        RESOLVE[Resolution Agent]
        COMM[Communication Agent]
    end

    subgraph Memory["Memory & Persistence"]
        RELATE[(Relate — Persistent Graph Memory)]
        SQLITE[(SQLite — Application DB)]
    end

    subgraph Models["AI Model Provider (Planned)"]
        OR[OpenRouter — Free Model]
    end

    SIM --> INGEST
    DEPLOY --> INGEST
    INGEST --> ORCH
    INGEST --> SQLITE
    INGEST --> RELATE

    ORCH --> TRIAGE
    ORCH --> INVEST
    ORCH --> RCA
    ORCH --> RESOLVE
    ORCH --> COMM

    TRIAGE --> RELATE
    INVEST --> RELATE
    RCA --> RELATE
    RESOLVE --> RELATE
    COMM --> RELATE

    TRIAGE --> SQLITE
    INVEST --> SQLITE
    RCA --> SQLITE
    RESOLVE --> SQLITE
    COMM --> SQLITE

    TRIAGE --> OR
    INVEST --> OR
    RCA --> OR
    RESOLVE --> OR
    COMM --> OR

    RESOLVE --> APPROVAL_UI
    USER --> APPROVAL_UI
    APPROVAL_UI --> ORCH

    ORCH --> DASH
    ORCH --> GRAPH_VIEW
    ORCH --> REPORT_VIEW

    DASH --> SQLITE
    GRAPH_VIEW --> RELATE
    REPORT_VIEW --> SQLITE
    REPORT_VIEW --> RELATE

    AUTH --> ORCH
    AUDIT --> SQLITE

    linkStyle default stroke-width:2px
    style RELATE fill:#e1f5e1,stroke:#2e7d32,stroke-width:3px
    style SQLITE fill:#e3f2fd,stroke:#1565c0,stroke-width:3px
```

### SQLite vs Relate — Separate Responsibilities

| | SQLite | Relate |
|---|---|---|
| **Purpose** | Operational source of truth | Semantic knowledge graph |
| **Stores** | Incident records, services, alerts, incident events, GraphSyncOutbox, idempotency keys, agent sessions, session logs, and session lifecycle data. | Nodes and edges: incidents, services, deployments, evidence, root causes, resolutions, lessons |
| **Optimized for** | Transactional reads/writes, structured queries | Graph traversal (dependency chains, evidence→cause chains, similar-incident lookup) |
| **Answers** | "What is the status of incident X?" | "What services does this incident affect? What evidence supports the root cause? What similar incidents were resolved how?" |

**Rule:** Never duplicate source of truth. SQLite is the operational source; Relate is the knowledge/graph projection. Synchronization is unidirectional: SQLite → Relate on state transitions.

---

## 6. Graph Data Model & Relationships

### Node Entities

| Label | Key Properties |
|---|---|
| `Service` | `id`, `name`, `description`, `owner_team`, `criticality`, `status`, `created_at`, `updated_at` |
| `Incident` | `id`, `title`, `description`, `severity`, `priority`, `status`, `source`, `fingerprint`, `detected_at`, `resolved_at`, `created_at`, `updated_at` |
| `Alert` | `id`, `source`, `metric`, `threshold`, `value`, `triggered_at`, `severity`, `created_at` |
| `Deployment` | `id`, `service_id`, `version`, `commit_sha`, `deployed_at`, `status`, `created_at` |
| `Agent` | `id`, `name`, `role`, `version`, `last_run_at`, `created_at` |
| `Evidence` | `id`, `type`, `source`, `content`, `timestamp`, `confidence`, `collected_by_agent_id`, `created_at` |
| `RootCause` | `id`, `title`, `description`, `likelihood`, `confidence`, `identified_by_agent_id`, `identified_at`, `created_at` |
| `Resolution` | `id`, `title`, `description`, `action_type`, `status`, `recommended_by_agent_id`, `approved_by`, `approved_at`, `executed_at`, `created_at` |
| `Lesson` | `id`, `title`, `description`, `category`, `applicability`, `learned_from_incident_id`, `created_by_agent_id`, `created_at` |

### Relationship Types

| Edge Type | Source → Target | Meaning |
|---|---|---|
| `AFFECTS` | Incident → Service | Incident impacts this service |
| `DEPENDS_ON` | Service → Service | Service depends on another service |
| `CHANGED` | Deployment → Service | Deployment changed this service |
| `TRIGGERED_BY` | Incident → Alert | Alert triggered this incident |
| `COLLECTED_BY` | Evidence → Agent | Agent collected this evidence |
| `SUPPORTS` | Evidence → RootCause | Evidence supports this root cause |
| `INDICATES` | Alert → RootCause | Alert indicates this root cause |
| `IDENTIFIED_BY` | RootCause → Agent | Agent identified this root cause |
| `RECOMMENDED_BY` | Resolution → Agent | Agent recommended this resolution |
| `RESOLVES` | Resolution → Incident | Resolution resolves this incident |
| `LEARNED_FROM` | Lesson → Incident | Lesson learned from this incident |
| `APPLIES_TO` | Lesson → Service | Lesson applies to this service |
| `SIMILAR_TO` | Incident → Incident | Incidents are similar (historical matching) |
| `HAS_EVIDENCE` | Incident → Evidence | Incident has this evidence |
| `HAS_ROOT_CAUSE` | Incident → RootCause | Incident has this root cause candidate |

### Graph Schema Diagram

```mermaid
graph TD
    S1[Service: Payment]:::service
    S2[Service: Orders]:::service
    S3[Service: Cart]:::service

    S2 -->|DEPENDS_ON| S1
    S3 -->|DEPENDS_ON| S1

    INC[Incident: Payment DB Failure]:::incident
    INC -->|AFFECTS| S1
    INC -->|AFFECTS| S2

    ALT[Alert: DB Latency Spike]:::alert
    ALT -->|TRIGGERED_BY| INC

    DEP[Deployment: v2.3.1 Payment]:::deployment
    DEP -->|CHANGED| S1

    E1[Evidence: DB Error Logs]:::evidence
    E2[Evidence: Deploy Timing]:::evidence
    INC -->|HAS_EVIDENCE| E1
    INC -->|HAS_EVIDENCE| E2
    E1 -->|COLLECTED_BY| A2[Agent: Investigation]:::agent
    E2 -->|COLLECTED_BY| A2

    RC[Root Cause: DB Connection Pool Exhaustion]:::rootcause
    E1 -->|SUPPORTS| RC
    DEP -->|INDICATES| RC
    RC -->|IDENTIFIED_BY| A3[Agent: Root Cause Analysis]:::agent
    INC -->|HAS_ROOT_CAUSE| RC

    RES[Resolution: Restart DB + Scale Pool]:::resolution
    RES -->|RECOMMENDED_BY| A4[Agent: Resolution]:::agent
    RES -->|RESOLVES| INC

    LESSON[Lesson: Pre-warm connection pools after deploy]:::lesson
    LESSON -->|LEARNED_FROM| INC
    LESSON -->|APPLIES_TO| S1

    PREV[Incident: Prior DB Outage]:::incident
    PREV -->|SIMILAR_TO| INC
    PREV_RES[Resolution: Scale Pool]:::resolution
    PREV_RES -->|RESOLVES| PREV

    classDef service fill:#e3f2fd,stroke:#1565c0
    classDef incident fill:#ffebee,stroke:#c62828
    classDef alert fill:#fff3e0,stroke:#ef6c00
    classDef deployment fill:#e8f5e9,stroke:#2e7d32
    classDef evidence fill:#f3e5f5,stroke:#7b1fa2
    classDef rootcause fill:#ffebee,stroke:#c62828
    classDef resolution fill:#e8f5e9,stroke:#2e7d32
    classDef lesson fill:#e1f5e1,stroke:#1b5e20
    classDef agent fill:#bbdefb,stroke:#0d47a1
```

---

## 7. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Backend API | Python + FastAPI | Incident ingestion, orchestration, agent execution, approval gateway |
| Graph memory | Relate (`relate-db` Python package, v1.5.0) | Persistent, connected graph; Cypher 25 via `db.execute(cypher, parameters)` |
| AI model access | OpenRouter (free model, planned) | LLM inference for all agents |
| Application DB | SQLite (implemented M2) | Structured incident records, audit logs, GraphSyncOutbox, idempotency keys |
| Frontend | React + TypeScript + Vite (planned) | Enterprise incident response dashboard |
| Testing | Pytest + frontend tools | Backend unit/integration tests; frontend component/E2E tests |
| Version control | Git + GitHub | Source control and CI |

---

## 8. Current Implementation Status

### ✅ M1 — Relate Integration Spike (COMPLETE)

**Objective:** Prove IncidentForce can connect to Relate, create graph entities, query relationships, persist data, close the database, and reopen it successfully.

**Verified results:**
- `relate-db==1.5.0` installed via `pip install relate-db`.
- Persistent graph store (`./data/incidentforce.rl`) opens successfully.
- Nodes and relationships written via Cypher 25 (`CREATE`, `MERGE`).
- Cypher queries return expected results (e.g., Incident → AFFECTS → Service, Evidence → SUPPORTS → Incident).
- Closing and reopening the store preserves all nodes and relationships.
- Idempotent writes (`MERGE` on `fingerprint`) do not create duplicate entities.
- Independent graph inspection via `inspect_graph.py` works.
- **7/7 pytest tests pass.**

**Files implemented:**
- `backend/app/graph/relate_client.py` — Single thread-bound `relate.connect()` wrapper.
- `backend/app/graph/relate_repository.py` — Domain graph operations with conflict retry.
- `backend/tests/test_relate_connection.py` — Connect, create, query, close, thread-bound tests.
- `backend/tests/test_relate_persistence.py` — Close/reopen persistence, idempotent MERGE tests.
- `backend/scripts/relate_spike.py` — End-to-end M1 demonstration script.
- `backend/scripts/inspect_graph.py` — Independent graph inspection script.
- `backend/requirements.txt` — Pinned dependencies.

### ✅ M2 — SQLite Application Layer & Ingestion (COMPLETE)

**Objective:** Implement operational persistence (SQLite) and incident ingestion/detection with duplicate detection, synchronized to Relate via a dedicated graph-writer thread.

**Verified results:**
- SQLite schema: incidents, services, incident events, GraphSyncOutbox, idempotency keys.
- FastAPI endpoints: `POST /api/v1/incidents`, `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}`, `GET /api/v1/incidents/{id}/events`, `PATCH /api/v1/incidents/{id}/status`.
- Incident fingerprint/hash for duplicate detection (new → `201`; duplicate → `200` returning existing incident).
- Lifecycle status transitions with validation.
- Audit logging of incident creation and status changes.
- GraphSyncOutbox for reliable SQLite → Relate synchronization (create_node, create_edge, create_alert).
- Dedicated graph-writer thread owning the single thread-bound Relate connection; API threads submit graph-sync work via queue/Future, avoiding WrongThread.
- FastAPI lifespan starts/stops the graph writer and recovers pending outbox events on startup.
- **64/64 pytest tests pass.**
- MVP scenario script: `python backend/scripts/run_mvp_scenario.py` — all 13 steps pass.

**Files implemented:**
- `backend/app/graph/manager.py` — Dedicated graph-writer thread + serialized work queue owning the Relate connection.
- `backend/app/graph/relate_client.py` — Single thread-bound `relate.connect()` wrapper (M1, unchanged).
- `backend/app/graph/relate_repository.py` — Domain graph operations with conflict retry (M1, unchanged).
- `backend/app/services/graph_sync.py` — SQLite→Relate outbox processing submitted to the writer thread.
- `backend/app/services/ingestion.py` — Incident creation, fingerprinting, duplicate detection, GraphSyncOutbox record creation.
- `backend/app/api/incidents.py` — FastAPI incident routes with lifecycle validation and 201/200 semantics.
- `backend/app/main.py` — FastAPI app with lifespan that starts/stops the graph writer.
- `backend/app/database.py` — SQLite engine, session, and table creation.
- `backend/app/models.py` — SQLAlchemy models (Incident, Service, IncidentEvent, GraphSyncOutbox, IdempotencyKey, Alert).
- `backend/app/schemas.py` — Pydantic v2 schemas.
- `backend/tests/test_incidents.py` — Incident API route tests.
- `backend/tests/test_graph_sync.py` — Graph sync tests via the writer thread.
- `backend/tests/test_incident_api_graph_sync.py` — Integration test: real lifespan + POST /api/v1/incidents → Relate AFFECTS edge.
- `backend/tests/test_relate_connection.py` — Relate connect/create/query/close/thread-bound tests (M1).
- `backend/tests/test_relate_persistence.py` — Relate close/reopen persistence, idempotent MERGE tests (M1).
- `backend/scripts/run_mvp_scenario.py` — M2 MVP demonstration script.
- `backend/requirements.txt` — Pinned dependencies.

### ✅ M3 — Agent Session Management (COMPLETE)

**Objective:** Implement generic session lifecycle management for all IncidentForce agents with validated transitions, append-only logs, and reporting.

**Verified results:**
- Generic `AgentSession` and `AgentSessionLog` SQLAlchemy models with cascade configuration.
- Validated state machine: `created → running → paused ↔ running → stopped | completed | failed` with terminal state protection (`stopped`, `completed`, `failed` are terminal).
- Five supported agent types: `triage`, `investigation`, `rca`, `resolution`, `communication` — validated on creation.
- FastAPI endpoints (11 routes): session creation, listing, retrieval, 6 lifecycle transitions, session logs, and report generation.
- Append-only `AgentSessionLog` entries with actor attribution stored in `log_metadata` (no schema migration required).
- Session reports with timezone-safe duration calculation, log count, and typed `AgentSessionLogRead` event history.
- Failure transition validation occurs **before** modifying `error_message` — invalid transitions leave no partial state.
- SQLite-only persistence (M3 does not create a separate Relate connection, graph writer, or independent graph sync).
- **58/58 dedicated session tests passing** (34 original + 24 new targeted tests covering duration, validation, actor attribution, retention, typed responses).
- **122/122 total backend tests passing** (M1 + M2 + M3).

**Files implemented:**
- `backend/app/models.py` — Added `AgentSession`, `AgentSessionLog`, `VALID_SESSION_STATUSES`, `SESSION_TRANSITIONS`, `TERMINAL_STATUSES`.
- `backend/app/schemas.py` — Added `AgentSessionBase`, `AgentSessionCreate`, `AgentSessionRead`, `AgentSessionLogRead`, `AgentSessionReport`, `AGENT_TYPES`, `VALID_SESSION_STATUSES`.
- `backend/app/services/session_service.py` — Core service: `create_session`, `get_session`, `list_sessions`, `start_session`, `pause_session`, `resume_session`, `stop_session`, `complete_session`, `fail_session`, `get_session_logs`, `get_session_report`, internal helpers (`_validate_transition`, `_transition_session`, `_add_log`, `_get_session_or_raise`).
- `backend/app/api/sessions.py` — 11 FastAPI routes with `ErrorResponse` mapping.
- `backend/tests/test_sessions.py` — 58 tests: model, service lifecycle, list/report, API, plus new targeted test classes for timezone-safe duration, failure transition validation, agent type validation, actor attribution, log retention, typed responses, report schema, existing lifecycle behavior.
- `backend/app/main.py` — Updated lifespan docstring and session router inclusion.
- `M3_REPORT.md` — Detailed milestone completion report.

---

## 9. Prerequisites

- **Python 3.11+**
- **pip** (Python package manager)
- **Node.js** (for the React frontend)
- **Git** (version control)

No cloud accounts or external infrastructure are required for M1. The Relate graph store is a local `.rl` file.

---

## 10. Installation & Setup

### 1. Clone the repository

```bash
git clone <repository-url>
cd IncidentForce
```

### 2. Create and activate a virtual environment

```bash
# Create virtual environment
python -m venv .venv

# Activate (Windows PowerShell)
.venv\Scripts\Activate.ps1

# Activate (Windows cmd)
.venv\Scripts\activate.bat

# Activate (macOS/Linux)
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install -r backend/requirements.txt
python -m pip install -e .
```

The requirements file installs the backend, test, CLI, and MCP dependencies. The editable install registers the `incidentforce` and `incidentforce-mcp` commands in the active environment.

### 4. Configure environment variables

Copy the example file and fill in your values:

```bash
cp .env.example .env
```

Edit `.env` with your settings (never commit actual secrets):

```
OPENROUTER_API_KEY=your-openrouter-api-key-here
OPENROUTER_MODEL=openrouter/free
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_TIMEOUT=30
INCIDENTFORCE_RELATE_STORE=./data/incidentforce.rl
SQLITE_DB_PATH=./data/incidentforce.db
INCIDENTFORCE_SECRET_KEY=<generate-a-private-secret>
INCIDENTFORCE_ACCESS_TOKEN_MINUTES=480
INCIDENTFORCE_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

The application starts without an OpenRouter key. AI requests return a clear configuration error until `OPENROUTER_API_KEY` is set. The model, API base URL, and timeout are optional and default to the values shown above. The key is read only by the backend and must never be placed in frontend environment variables. Generate the JWT secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`; keep `.env` private and out of Git. The Relate SDK uses its default full durability mode; there is no runtime `RELATE_DURABILITY_MODE` setting.

### 5. Verify installation

```bash
python -c "import relate; print(relate.__version__)"
```

Expected output: `1.5.0`

---

## 11. Running the Relate Integration Spike

### Run the M1 spike script

The spike creates sample Service, Incident, and Evidence entities; links them with `AFFECTS` and `SUPPORTS` relationships; queries the graph; closes and reopens the persistent store; verifies data survives; and tests idempotent `MERGE` writes.

```bash
# From the project root, with the virtual environment activated
python backend/scripts/relate_spike.py
```

**Expected output:**
```
=== IncidentForce M1 Relate Spike ===
Store path: ./data/incidentforce.rl

-- Creating Service, Incident, Evidence nodes --
Nodes created.

-- Creating relationships --
Relationships created.

-- Cypher query: Incident AFFECTS Service --
  INC-001 AFFECTS Payment (impact=high)

-- Cypher query: Evidence SUPPORTS Incident --
  E-001 SUPPORTS INC-001 (strength=strong)

-- Closing and reopening the persistent store --
Connection closed.
After reopen, Incident INC-001 affects: ['Orders', 'Payment']
Evidence SUPPORTS relationship survived reopen.

-- Idempotent MERGE test --
MERGE count after 2 writes: 1 (expected 1)

=== M1 Relate Spike: ALL CHECKS PASSED ===
```

### Run the test suite

```bash
pytest backend/tests/ -v
```

**Expected output:** 122/122 tests pass (M1 Relate + M2 SQLite/ingestion/graph sync + M3 Session Management).

### Run the M2 MVP scenario

```bash
# From the project root, with the virtual environment activated
python backend/scripts/run_mvp_scenario.py
```

The scenario submits an incident through the real `POST /api/v1/incidents` API, verifies duplicate detection (201/200), lifecycle transitions, SQLite persistence, and Relate graph synchronization (Incident → AFFECTS → Service) through the dedicated graph-writer thread — all 13 steps pass.

### Inspect the graph independently

The persistent store is at `./data/incidentforce.rl`. Judges/evaluators can inspect it **without running the FastAPI application**.

#### Option A: Python API (no CLI required)

```python
import relate

db = relate.connect("./data/incidentforce.rl")

# All nodes
for row in db.execute("MATCH (n) RETURN labels(n) AS labels, n.id AS id LIMIT 25"):
    print(row)

# All relationships
for row in db.execute("MATCH (a)-[r]->(b) RETURN type(r) AS type, a.id AS src, b.id AS dst LIMIT 25"):
    print(row)

# Incident AFFECTS Service
for row in db.execute("MATCH (i:Incident)-[r:AFFECTS]->(s:Service) RETURN i.id, s.name, r.impact_level"):
    print(row)

db.close()
```

Or use the provided inspection script:

```bash
python backend/scripts/inspect_graph.py
```

#### Option B: Relate CLI (must be installed separately)

The `relate` CLI is a separate binary, not part of the `relate-db` Python package. Install per [relatedb.ai docs](https://relatedb.ai/docs/get-started/install/):

```bash
# macOS/Linux
curl -sSfL https://relatedb.ai/install.sh | bash

# Windows (PowerShell)
irm https://relatedb.ai/install.ps1 | iex
```

Then inspect the store:

```bash
# Read-only inspection (all nodes)
relate --database ./data/incidentforce.rl --read-only --mode json "MATCH (n) RETURN n LIMIT 25"

# Incident → Service relationships
relate --database ./data/incidentforce.rl --read-only "MATCH (i:Incident)-[:AFFECTS]->(s:Service) RETURN i.id, s.name"

# Evidence → Incident relationships
relate --database ./data/incidentforce.rl --read-only "MATCH (e:Evidence)-[:SUPPORTS]->(i:Incident) RETURN e.id, i.id"
```

> **Important:** A `.rl` file cannot be opened read-only while the FastAPI backend holds the write lock. Either stop the backend first, use a directory store, or query via the Python API while the backend is running.

---

## 12. Example Graph Queries

All queries use parameter binding (`$name`) — never string interpolation — per `relate-db` best practice.

### Incident investigation

```cypher
MATCH (i:Incident {id: $id})-[:HAS_EVIDENCE]->(e:Evidence)-[:COLLECTED_BY]->(a:Agent)
RETURN e, a ORDER BY e.timestamp
```

### Service dependency traversal (blast radius)

```cypher
MATCH (s:Service {name: $name})-[:DEPENDS_ON*]->(dep:Service)
RETURN dep
```

### Historical incident retrieval

```cypher
MATCH (i:Incident {id: $id})-[:SIMILAR_TO]->(prev:Incident)-[:RESOLVES]->(r:Resolution)
RETURN prev, r
```

### Root cause correlation

```cypher
MATCH (e:Evidence)-[:SUPPORTS]->(rc:RootCause)<-[:IDENTIFIED_BY]-(a:Agent)
RETURN rc, a.confidence
```

### Resolution recommendations

```cypher
MATCH (cur:Incident {id: $id})-[:SIMILAR_TO]->(prev:Incident)<-[:RESOLVES]-(r:Resolution)
WHERE r.status = 'executed'
RETURN r
```

### Knowledge accumulation

```cypher
MATCH (i:Incident {id: $id})<-[:LEARNED_FROM]-(l:Lesson)-[:APPLIES_TO]->(s:Service)
RETURN l, s
```

### Duplicate-incident upsert (idempotent)

```cypher
MERGE (i:Incident {fingerprint: $fingerprint})
ON CREATE SET i.id = $id, i.title = $title, i.detected_at = $detected_at
ON MATCH SET i.updated_at = $updated_at
RETURN i
```

---

## 13. Project Roadmap

| Milestone | Objective | Status |
|---|---|---|
| M1 | Relate Integration | Complete |
| M2 | SQLite Application Layer & Incident Ingestion | Complete |
| M3 | Agent Session Management | Complete |
| M4 | Agent Capability Registry | Complete |
| M5 | Website Monitoring Agent | Complete |
| M6 | Dashboard Redesign around Agents and Sessions | Complete |
| M7 | OpenRouter AI Integration | Implemented (advisory assistant) |
| M8 | CLI and MCP Integration | Implemented |
| M9 | Team Collaboration, Permissions, Reports and Notifications | Implemented; final MCP regression environment check pending |
| M10 | Final Testing, Security and Deployment | Planned |

See `DEVELOPMENT_ROADMAP.md` for detailed milestone specifications, acceptance criteria, and git checkpoint strategy.

---

## 14. Safety & Human Approval Principles

- **No agent executes sensitive actions without explicit human approval.** Approval state is stored in SQLite with approver identity, timestamp, and rationale (audit log).
- **Recovery actions are simulated in the MVP.** No real infrastructure is modified.
- **Graph storage does not automatically solve concurrency.** Relate persists knowledge; SQLite + the orchestrator handle concurrency, locking, task ownership, and coordination.
- **Single writer per Relate store.** The FastAPI process is the sole writer; all agent graph writes are serialized through `RelateRepository`.
- **Write-write conflicts are retried** with bounded exponential backoff; Relate does not auto-retry.
- **Idempotency keys** prevent duplicate graph nodes/edges and conflicting actions.
- **Secrets are loaded from environment variables only.** Never logged; never committed to the repository.

---

## 15. Hackathon Information

### MVP Demonstration Scenario

The planned hackathon demonstration uses a simulated e-commerce environment:

1. **Payment Service** experiences a database-related failure.
2. **Orders Service** depends on Payment Service.
3. A recent **deployment** is available as evidence.
4. The system detects and creates an incident.
5. Five agents investigate and collaborate through shared Relate graph memory.
6. Relate connects the incident, services, deployment, evidence, previous incidents, and resolutions.
7. The RCA agent identifies a likely root cause.
8. The Resolution agent recommends a recovery.
9. A human approves the simulated recovery.
10. The system generates a final incident report and stores lessons in Relate.

**The demonstration must visibly prove that Relate is being used as persistent, connected graph memory.** Judges can inspect the stored graph directly via the Python API or `relate` CLI.

### For Judges: Inspecting the Persistent Graph

The graph store is a local file at `./data/incidentforce.rl` (created by running the spike script). You can inspect it without the application running:

**Via Python:**
```python
import relate
db = relate.connect("./data/incidentforce.rl")
rows = db.execute("MATCH (n) RETURN n LIMIT 25")
for row in rows:
    print(row)
db.close()
```

**Via CLI** (if `relate` binary is installed):
```bash
relate --database ./data/incidentforce.rl --read-only "MATCH (n) RETURN n LIMIT 25"
```

### Documentation

| Document | Location | Purpose |
|---|---|---|
| Project Specification | `PROJECT_SPEC.md` | Complete product specification |
| System Architecture | `ARCHITECTURE.md` | Component responsibilities, Mermaid diagrams |
| Graph Schema | `GRAPH_SCHEMA.md` | Relate entities, relationships, Cypher patterns |
| Agent Design | `AGENT_DESIGN.md` | Five agent roles, inputs, outputs, collaboration |
| Development Roadmap | `DEVELOPMENT_ROADMAP.md` | Ordered implementation milestones |
| Technical Decisions | `TECHNICAL_DECISIONS.md` | Technology choices, trade-offs, risks |
| M1 Relate Report | `M1_RELATE_REPORT.md` | M1 spike results and verified behaviors |
| Folder Structure | `FOLDER_STRUCTURE.md` | Proposed repository layout |

---

## M10. Hackathon Demo and Deployment

### Backend

Run from the repository root with the project virtual environment active. Copy `.env.example` to `.env`, replace the JWT placeholder with a private generated value, and add an OpenRouter key only if AI calls are part of the demo.

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
python -m pip install -e .
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set the generated value as `INCIDENTFORCE_SECRET_KEY` in `.env`. Keep `SQLITE_DB_PATH` and `INCIDENTFORCE_RELATE_STORE` on persistent local storage. The backend applies Alembic migrations to the configured SQLite database during startup. To run the same upgrade explicitly, with `.env` loaded first:

```powershell
python -c "from dotenv import load_dotenv; load_dotenv(); from backend.app.migrations import upgrade_database; upgrade_database()"
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --workers 1 --env-file .env
```

Use one backend process and one Uvicorn worker for a given Relate store; Relate is embedded and has a single-writer lock. The public health endpoint is `GET /health`. The first account registered becomes the initial owner, so perform bootstrap only over a trusted network. Back login and bootstrap with edge-level rate limiting.

### Frontend and CORS

Build the existing Vite frontend and host `frontend/dist`. For a same-origin deployment, reverse proxy `/api/*` and `/health` to the backend and leave `VITE_API_BASE` empty. For separate origins, set `VITE_API_BASE` before building and configure the backend `INCIDENTFORCE_CORS_ORIGINS` as a comma-separated list of exact frontend origins; wildcard origins are rejected.

```powershell
cd frontend
npm ci
npx tsc -b
npm run build
```

Never put `OPENROUTER_API_KEY`, `INCIDENTFORCE_SECRET_KEY`, or backend tokens in `VITE_*` variables or frontend assets. For local development, run `npm run dev`; Vite proxies `/api` and `/health` to `127.0.0.1:8000`.

### Operations and deployment limits

- Set `OPENROUTER_API_KEY` only in the backend environment. AI endpoints are advisory and return errors when the provider is unavailable or unconfigured.
- Set `INCIDENTFORCE_RELATE_STORE` to the persistent `.rl` path. `RELATE_STORE_PATH` remains a supported legacy alias. Relate uses its SDK's default full durability behavior.
- Configure a reverse proxy or API gateway to rate-limit login, registration/bootstrap, and invitation acceptance. Limits must apply across workers; the application has no login throttle.
- Back up both SQLite and Relate data. Stop the backend cleanly before copying the SQLite database and Relate store so committed state is flushed. Store backups outside the web root, restrict access, and periodically test restoration.
- Use HTTPS, restrict network access to the API, protect `.env`, rotate signing/provider credentials, and monitor disk space and `/health`.
- There is no Docker configuration. This deployment uses the existing single-process Python service and static Vite output; keeping the embedded Relate writer in one process avoids adding an unnecessary container coordinator.

See [backend/M10_REPORT.md](backend/M10_REPORT.md) for verification, security review, and known limitations.

---

## License

Apache-2.0

---

*IncidentForce — built for autonomous, graph-powered incident response.*
