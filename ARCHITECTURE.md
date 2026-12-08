# IncidentForce — System Architecture

**Version:** 1.0 (MVP)
**Status:** Draft — pre-implementation

---

## 1. Stack Summary

| Layer | Technology | Purpose |
|---|---|---|
| Backend API | Python + FastAPI | Incident ingestion, orchestration, agent execution, approval gateway |
| Session Management | FastAPI + SQLAlchemy (M3) | Generic agent session lifecycle, validated transitions, append-only logs, reports |
| Graph memory | Relate (`relate-db` Python package, v1.5.0) | Persistent, connected graph; Cypher 25 via `db.execute(cypher, parameters)`; single `.rl` file |
| AI model access | OpenRouter (free model) | LLM inference for all agents |
| Application DB | SQLite + SQLAlchemy 2.x | Operational source of truth: services, incidents, alerts, incident events, agent sessions, session logs, graph sync outbox, idempotency keys |
| Frontend | React + TypeScript + Vite | Enterprise incident response dashboard |
| Testing | Pytest + frontend tools | Backend unit/integration tests; frontend component/E2E tests |
| Version control | Git + GitHub | Source control and CI |

---

## 2. Separation of Concerns: SQLite vs Relate

**SQLite (Application Database)** — structured, relational, operational state:
- Incident records (CRUD, status, severity, timestamps)
- Audit logs (who changed what, when)
- Human approval state (pending/approved/rejected, approver, timestamp)
- API keys and auth
- Orchestration state (task ownership, retries, agent execution status)
- Idempotency keys (prevent duplicate actions)

**Relate (Graph Memory)** — connected, persistent, semantic knowledge:
- Nodes: Incidents, Services, Alerts, Deployments, Agents, Evidence, Root Causes, Resolutions, Lessons Learned
- Edges: AFFECTS, DEPENDS_ON, CHANGED, SUPPORTS, RESOLVES, LEARNED_FROM, COLLECTED_BY, IDENTIFIED_BY, RECOMMENDED_BY
- Traversal: service dependency chains, similar historical incidents, evidence → root cause chains, lesson → incident lineage

**Rule:** Never duplicate source of truth. If a fact belongs in both (e.g., incident status), SQLite is the operational source and Relate is the knowledge/graph projection. Synchronization is unidirectional: SQLite → Relate on state transitions.

---

## 3. Component Architecture (Mermaid)

```mermaid
flowchart TD
    subgraph External["External / Simulated Sources"]
        SIM[Simulated Monitoring / Alerts]
        DEPLOY[Simulated Deployment Pipeline]
        USER[(Human Operator)]
    end

    subgraph Frontend["Frontend — React + TS + Vite"]
        DASH[Incident Dashboard]
        GRAPH_VIEW[Graph Knowledge Visualization]
        APPROVAL_UI[Human Approval Interface]
        REPORT_VIEW[Incident Reports]
    end

    subgraph API["Backend — FastAPI (Python)"]
        INGEST[Incident Ingestion & Detection]
        SESSIONS[Agent Session Management]
        ORCH[Agent Orchestrator]
        AUTH[Auth & API Gateway]
        AUDIT[Audit Log]
    end

    subgraph Agents["Specialized AI Agents"]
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

    subgraph Models["AI Model Provider"]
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

    API --> SESSIONS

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

    SESSIONS --> SQLITE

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
    style SESSIONS fill:#fff3e0,stroke:#ef6c00,stroke-width:3px
```

> **Implementation status:** M1–M3 are implemented. The orchestrator, specialized agent execution, authentication, approval gateway, and OpenRouter integration shown below represent planned architecture components unless explicitly identified as implemented.
---

## 4. Component Responsibilities

### Incident Ingestion & Detection
- Receives simulated alerts/events from the e-commerce simulation.
- Runs duplicate-incident detection (fingerprint on source + signature).
- Creates incident record in SQLite and incident node in Relate.
- Emits an `incident.created` event to the orchestrator.

### Agent Session Management (M3)
- Provides generic session lifecycle infrastructure for five planned agent types (triage, investigation, RCA, resolution, communication). This milestone implements session management, not specialized agent execution.
- Validated state machine: `created → running → paused ↔ running → stopped | completed | failed` with terminal state protection.
- FastAPI endpoints: `POST /api/v1/sessions`, `GET /api/v1/sessions`, `GET /api/v1/sessions/{id}`, `POST /api/v1/sessions/{id}/start|pause|resume|stop|complete|fail`, `GET /api/v1/sessions/{id}/logs`, `GET /api/v1/sessions/{id}/report`.
- Append-only `AgentSessionLog` with actor attribution stored in `log_metadata`.
- Session reports with timezone-safe duration, log count, and typed event history.
- Failure transition validation before modifying session state.
- SQLite-only persistence — does not create a separate Relate connection, graph writer, or independent graph sync.

### Agent Orchestrator
- Owns the incident lifecycle state machine.
- Assigns task ownership to agents (one owner per task).
- Manages concurrent agent execution via asyncio.
- Implements retry/backoff for agent failures.
- Enforces the human-approval gate before sensitive actions.
- Writes orchestration state and audit logs to SQLite.
- Coordinates graph writes to Relate after each agent completes.

### Specialized Agent Execution (5 agents)
- Each agent is an async callable with: input context, LLM invocation via OpenRouter, output artifact, and graph write.
- Agents read context from Relate + SQLite before acting.
- Agents write findings (evidence, root cause, resolution, lesson) back to Relate.
- Each agent reports execution status (pending/running/completed/failed) to SQLite.

### Relate Graph Memory (verified SDK: `relate-db`)

Relate is an embedded Cypher graph database (relatedb.ai), version 1.5.0, written in Rust with a Python binding distributed as the `relate-db` PyPI package (`import relate`).

**Verified API:**
```python
import relate
db = relate.connect(":memory:")           # in-memory, gone at exit
# or durable:
db = relate.connect("./incidentforce.rl")  # single .rl file, or a directory
db.execute("CREATE (n:Incident {id: $id})", {"id": "INC-001"})
rows = db.execute("MATCH (n:Incident) RETURN n.id AS id")
```

**Persistence:** A store is a single `.rl` file, a directory, or `:memory:`. Durability uses a fsync'd write-ahead log (WAL) plus Parquet checkpoints. Default durability mode is `full` (acknowledge after WAL barrier). The graph survives application restarts when opened against a `.rl` file or directory.

**Concurrency model (critical):**
- **One writer per process.** A second process opening the same store for writing fails with `storage locked: <path>` (exit code 5, not retryable until the writer exits). A `.rl` file cannot even be opened read-only beside a writer; a directory store can.
- **Thread-bound connection:** A Python `Database` connection belongs to the thread that opened it; using it from another thread raises `WrongThread`. All Relate access in the FastAPI backend must go through a single, connection-serialized path (e.g., one dedicated writer thread or a lock-guarded connection in the event loop thread).
- **Write-write conflicts:** Two transactions changing the same node/relationship produce a retryable conflict (exit code 5, `retryable: true`). Relate does **not** auto-retry; the client (orchestrator) must retry. Write skew is not detected — two transactions writing different elements both commit even if each read what the other wrote.
- **Single-level transactions only:** No nested transactions or savepoints.
- **Agents share graph memory:** All five agents run inside the single FastAPI process, which is the sole writer to Relate. Agent graph reads/writes are serialized through the orchestrator's `RelateRepository` (one connection, lock-guarded). Agents do not open separate Relate processes. Reads are concurrent and consistent (each reads the graph as of the last commit before it started); writes commit one at a time.

**Repository adapter:** `backend/app/graph/repository.py` wraps `relate.connect()` + `db.execute()`. All graph writes route through this single adapter so the single-writer constraint is never violated. The adapter exposes Cypher-typed methods (`create_node`, `create_edge`, `query`, `begin_transaction` with retry on conflict) and never exposes raw `relate` objects outside the graph layer.

**Inspectability:** Judges can inspect the stored graph directly via the `relate` CLI (`relate --database ./incidentforce.rl --read-only "MATCH (n) RETURN n"`) or by opening the `.rl` file with any Relate client. The FastAPI backend also exposes a `/graph/export` endpoint returning JSON.

**Replaces prior unverified note:** All Relate integration details below are verified against the official `relate-db` SDK (v1.5.0), not invented. Remaining unknowns are explicitly marked in TECHNICAL_DECISIONS.md.

### AI Model Provider (OpenRouter)
- Unified LLM access point; free model initially.
- Handles model timeouts, rate limits, retries with jitter, and circuit breaking.
- Never logs prompts/responses containing secrets.

### Application Persistence (SQLite)
- Operational source of truth for incidents, approvals, audit logs, auth, orchestration state.
- Separate from Relate; not used for graph traversal or semantic knowledge.

### Human Approval
- Approval/reject UI for sensitive recovery actions.
- Stores approval state, approver identity, timestamp, and rationale in SQLite.
- Blocks resolution execution until approval granted.

### Frontend Dashboard
- React + TypeScript + Vite.
- Consumes FastAPI REST endpoints.
- Displays incident overview, agent status, timeline, RCA, recommendations, approval UI, graph visualization, reports.
- Design via Impeccable when frontend implementation begins.

---

## 5. Incident Lifecycle — Sequence Diagram (Mermaid)

```mermaid
sequenceDiagram
    participant SIM as Simulated Source
    participant INGEST as Ingestion & Detection
    participant ORCH as Agent Orchestrator
    participant SQL as SQLite
    participant RELATE as Relate Graph
    participant OR as OpenRouter
    participant TRIAGE as Triage Agent
    participant INVEST as Investigation Agent
    participant RCA as RCA Agent
    participant RESOLVE as Resolution Agent
    participant COMM as Communication Agent
    participant USER as Human Operator
    participant UI as Dashboard UI

    SIM->>INGEST: alert / event (Payment DB failure)
    INGEST->>SQL: duplicate detection + create incident record
    INGEST->>RELATE: create Incident node
    INGEST->>ORCH: incident.created
    ORCH->>TRIAGE: triage(incident context)
    TRIAGE->>OR: classify + severity + affected services
    OR-->>TRIAGE: result
    TRIAGE->>RELATE: write triage findings + AFFECTS edges
    TRIAGE->>SQL: update incident severity/status
    TRIAGE->>ORCH: triage.complete
    ORCH->>INVEST: investigate(incident + graph context)
    INVEST->>RELATE: query service dependencies + prior incidents
    INVEST->>OR: gather evidence from logs/metrics/deployments
    OR-->>INVEST: evidence
    INVEST->>RELATE: write Evidence nodes + timeline + SUPPORTS edges
    INVEST->>ORCH: investigation.complete
    ORCH->>RCA: root-cause-analysis(incident + evidence + graph)
    RCA->>RELATE: traverse evidence → service → deployment
    RCA->>OR: correlate + identify likely root cause
    OR-->>RCA: root cause + confidence
    RCA->>RELATE: write Root Cause node + SUPPORTS/IDENTIFIED_BY edges
    RCA->>ORCH: rca.complete
    ORCH->>RESOLVE: recommend-resolution(incident + root cause + prior resolutions)
    RESOLVE->>RELATE: query prior Resolution nodes (LEARNED_FROM similar incidents)
    RESOLVE->>OR: recommend corrective actions + recovery plan
    OR-->>RESOLVE: recommendation
    RESOLVE->>RELATE: write Resolution node + RECOMMENDED_BY edge
    RESOLVE->>SQL: create pending approval record
    RESOLVE->>ORCH: resolution.recommended (pending approval)
    ORCH->>UI: show approval interface
    UI->>USER: present recovery recommendation
    USER->>UI: approve / reject
    UI->>ORCH: approval.decision
    ORCH->>SQL: update approval state + audit log
    alt approved
        ORCH->>RESOLVE: execute-recovery (simulated)
        RESOLVE->>RELATE: write recovery result edge
    else rejected
        RESOLVE->>RELATE: write rejection record
    end
    ORCH->>COMM: generate-report(incident + all findings)
    COMM->>RELATE: query full incident subgraph
    COMM->>OR: compose incident summary + technical report
    OR-->>COMM: report text
    COMM->>RELATE: write Lesson node + LEARNED_FROM edge
    COMM->>SQL: store final report + mark incident resolved
    COMM->>ORCH: incident.closed
    ORCH->>UI: publish report + update dashboard
```

---

## 6. Data Flow Summary

1. **Detection → Creation:** Simulated alert → SQLite incident record + Relate Incident node.
2. **Triage:** LLM classifies → Relate triage findings + AFFECTS edges → SQLite severity/status.
3. **Investigation:** Relate dependency traversal + LLM evidence gathering → Relate Evidence nodes + timeline.
4. **RCA:** Relate evidence→service→deployment traversal + LLM correlation → Relate Root Cause node + confidence.
5. **Resolution:** Relate prior-resolution retrieval + LLM recommendation → Relate Resolution node + SQLite pending approval.
6. **Approval:** Human approves/rejects via UI → SQLite approval state + audit log.
7. **Recovery (simulated):** Resolution execution → Relate recovery result edge.
8. **Communication:** Relate full subgraph query + LLM report composition → Relate Lesson node + SQLite final report.
9. **Knowledge:** Lesson LEARNED_FROM Incident persists in Relate for future reuse.

---

## 7. Concurrency & Safety Model

**Task ownership:** Orchestrator assigns exactly one owner per task; stored in SQLite. No two agents execute the same task simultaneously.

**Concurrent execution:** Agents run as asyncio tasks within the single FastAPI process; isolated contexts; all Relate graph writes are serialized through the `RelateRepository` (one `relate.connect()` connection, lock-guarded in the event-loop thread) to satisfy Relate's single-writer-per-process constraint. Reads are concurrent and consistent.

**Relate-specific concurrency:**
- **Single writer per process:** The FastAPI process is the only writer to the Relate store. No second process opens the store for writing. If a second process attempts it, Relate returns `storage locked` (exit code 5).
- **Write-write conflict retry:** The orchestrator retries agent graph writes that fail with a retryable write-write conflict (bounded retries, exponential backoff). Relate does not auto-retry.
- **No write skew detection:** Two agents writing different nodes/relationships both commit even if each read what the other wrote. The application guards read/write dependencies itself (e.g., via idempotency keys in SQLite).
- **Thread-bound Python connection:** `relate.connect()` returns a connection tied to the opening thread. The `RelateRepository` pins its connection to the main event-loop thread and never passes it across threads.

**Conflicting actions:** Human approval gate + idempotency keys (SQLite) prevent duplicate or conflicting recovery actions.

**Failures:** Bounded retries with exponential backoff; failed agent transitions incident to `failed` state with alert; does not block other agents unless dependency required.

**Graph is not a coordination layer:** Relate persists knowledge; SQLite + orchestrator handle concurrency, locking, task ownership, and coordination.

---

## 8. Security

- API authentication via bearer tokens / API keys (stored hashed in SQLite).
- Secrets (OpenRouter key, Relate credentials) loaded from environment variables only; never logged.
- Audit log: every state change, approval, and agent action recorded in SQLite with actor, timestamp, and payload hash.
- Model prompts/responses scrubbed of secrets before logging.
