# IncidentForce — Development Roadmap

**Version:** 1.0 (MVP / Hackathon)
**Status:** Draft — pre-implementation

---

## Roadmap Philosophy

Prioritize a **functional end-to-end incident workflow** over many incomplete features. Each milestone is testable and ends with a git checkpoint. The MVP scenario (Payment Service DB failure → five agents → Relate graph → human approval → incident report) must be demonstrable by the final milestone.

---

## Milestone M1 — Project Scaffold & Relate Spike

**Objective:** Set up repository structure, configure tooling, and validate Relate connectivity/persistence using the official `relate-db` SDK (the highest-risk dependency, now verified).

**Features:**
- Git repo initialized with folder structure (see below).
- `PROJECT_SPEC.md`, `ARCHITECTURE.md`, `GRAPH_SCHEMA.md`, `AGENT_DESIGN.md`, `DEVELOPMENT_ROADMAP.md`, `TECHNICAL_DECISIONS.md` in place.
- Python environment + FastAPI skeleton (no business logic yet).
- Relate spike using `relate-db`: `pip install relate-db` (declared, not installed yet); `import relate`; `relate.connect("./test.rl")`; `db.execute()` create node + edge + read back; close process; reopen; verify persistence. Also verify `storage locked` behavior on second writer.
- OpenRouter API key configured (env var); test a single LLM call.
- `.gitignore`, `requirements.txt` (pinned, not yet installed), `README.md`.

**Files/Modules Expected:**
- `backend/app/main.py` (FastAPI health endpoint only)
- `backend/tests/`
- `frontend/` (Vite + React + TS scaffold, no pages yet)
- `scripts/relate_persistence_test.py` — real persistence test (create → close → reopen → verify)

**Dependencies:**
- Python 3.11+, FastAPI, uvicorn, httpx (OpenRouter), pytest, python-dotenv.
- `relate-db` (declared in requirements.txt; installed during M1 spike).
- Node.js, Vite, React, TypeScript.

**Tests & Acceptance Criteria:**
- `GET /health` returns 200.
- Relate persistence test passes: create node + edge → close process → reopen store → read same node/edge (persistence proven).
- Second concurrent writer attempt returns `storage locked` (verified single-writer behavior).
- OpenRouter test call returns a completion.
- `pytest` collects and passes.

**Risks:**
- Relate single-writer constraint misunderstood → spike verifies actual behavior; adapter designed around it.
- OpenRouter free model rate limits during demo.

**Git Checkpoint:** `m1-scaffold-and-relate-spike` — tagged, green CI.

---

## Milestone M2 — SQLite Application Layer & Ingestion

**Objective:** Implement operational persistence (SQLite) and incident ingestion/detection with duplicate detection.

**Features:**
- SQLite schema: incidents, audit_logs, approvals, api_keys, orchestration_state, idempotency_keys.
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

## Milestone M3 — Relate Graph Memory Integration

**Objective:** Implement the `relate-db`-backed graph repository and write the core schema entities/edges; prove graph persistence + inspectability using the verified SDK.

**Features:**
- `RelateRepository` wrapper over `relate.connect()` + `db.execute()` (verified `relate-db` SDK).
- Single connection, lock-guarded in event-loop thread (thread-bound Python connection).
- Graph node/edge creation via Cypher for: Service, Incident, Alert, Deployment, Evidence, Root Cause, Resolution, Lesson, Agent.
- Edge types: AFFECTS, DEPENDS_ON, CHANGED, TRIGGERED_BY, COLLECTED_BY, SUPPORTS, IDENTIFIED_BY, RECOMMENDED_BY, RESOLVES, LEARNED_FROM, SIMILAR_TO, APPLIES_TO, HAS_EVIDENCE, HAS_ROOT_CAUSE.
- Graph traversal helpers (Cypher): service dependencies, incident evidence timeline, similar incidents, prior resolutions.
- `MERGE`-based idempotent writes (fingerprint/id keys).
- Persistence verified across restart; graph dump/export for judge inspection (`/graph/export` JSON endpoint + `relate` CLI).
- Write-write conflict retry with bounded backoff.

**Files/Modules Expected:**
- `backend/app/graph/client.py` (Relate connection management)
- `backend/app/graph/schema.py` (node/edge type definitions, Cypher templates)
- `backend/app/graph/repository.py` (graph write/read operations, conflict retry)
- `backend/tests/test_graph.py`
- `scripts/export_graph.py`

**Dependencies:** M2 complete. `relate-db` (installed in M1).

**Tests & Acceptance Criteria:**
- Create Service nodes + DEPENDS_ON edge; traverse and return dependent services via Cypher.
- Create Incident + AFFECTS edges; retrieve affected services.
- Graph persists across process restart (close → reopen → verify).
- `scripts/export_graph.py` produces inspectable JSON.
- Pytest: graph repository tests pass using real `relate-db` (no mock in production path).
- Idempotent `MERGE` on re-ingestion does not duplicate nodes.

**Risks:** Relate API usage differs from proposal → `RelateRepository` adapter isolates impact; schema/Cypher adapted. Thread-bound connection respected.

**Git Checkpoint:** `m3-relate-graph-memory` — tagged, green CI.

---

## Milestone M4 — Agent Orchestrator & Triage Agent

**Objective:** Implement the orchestration state machine and the first agent (Triage).

**Features:**
- Agent Orchestrator: incident lifecycle state machine, task ownership, asyncio agent execution, retry/backoff.
- Triage Agent: classify incident, severity/priority, affected services; writes to Relate + SQLite.
- Endpoint: `POST /incidents/{id}/triage`.
- Agent status tracking (pending/running/completed/failed) in SQLite.

**Files/Modules Expected:**
- `backend/app/orchestrator/state_machine.py`
- `backend/app/orchestrator/orchestrator.py`
- `backend/app/agents/triage.py`
- `backend/app/agents/base.py` (common Agent interface)
- `backend/app/agents/llm.py` (OpenRouter client wrapper)
- `backend/tests/test_triage.py`, `backend/tests/test_orchestrator.py`

**Dependencies:** M3 complete. OpenRouter client.

**Tests & Acceptance Criteria:**
- Orchestrator advances incident through states correctly.
- Triage produces severity/priority/affected services; writes Relate edges + SQLite record.
- Failed Triage retries then marks failed without crashing orchestrator.
- Pytest: orchestrator + triage tests pass.

**Risks:** LLM output parsing variability — add output validator/fallback.

**Git Checkpoint:** `m4-orchestrator-triage` — tagged, green CI.

---

## Milestone M5 — Investigation & RCA Agents

**Objective:** Implement evidence collection and root cause analysis agents.

**Features:**
- Investigation Agent: gather logs/metrics/alerts/deployments; build timeline; write Evidence nodes + timeline to Relate.
- RCA Agent: correlate evidence + graph; identify root cause; confidence + supporting evidence; write Root Cause nodes.
- Graph context retrieval: service dependencies, prior similar incidents.
- Endpoint: `POST /incidents/{id}/investigate`, `POST /incidents/{id}/rca`.

**Files/Modules Expected:**
- `backend/app/agents/investigation.py`
- `backend/app/agents/rca.py`
- `backend/app/services/evidence.py` (simulated log/metric fetch)
- `backend/tests/test_investigation.py`, `backend/tests/test_rca.py`

**Dependencies:** M4 complete.

**Tests & Acceptance Criteria:**
- Investigation writes Evidence nodes + HAS_EVIDENCE edges.
- RCA writes Root Cause node + SUPPORTS edges + confidence.
- RCA traverses service dependency graph (blast radius).
- Pytest: investigation + RCA tests pass.

**Risks:** Evidence sources simulated; real log parsing deferred.

**Git Checkpoint:** `m5-investigation-rca` — tagged, green CI.

---

## Milestone M6 — Resolution Agent & Human Approval Gate

**Objective:** Implement resolution recommendation with human approval gate.

**Features:**
- Resolution Agent: retrieve prior resolutions (similar incidents); recommend corrective actions; prepare recovery plan.
- Human Approval UI endpoint: `POST /incidents/{id}/approve`, `POST /incidents/{id}/reject`.
- Approval state stored in SQLite; Resolution execution blocked until approved.
- Simulated recovery execution (no real infra changes).

**Files/Modules Expected:**
- `backend/app/agents/resolution.py`
- `backend/app/api/approvals.py`
- `backend/app/services/approval.py`
- `backend/tests/test_resolution.py`, `backend/tests/test_approval.py`

**Dependencies:** M5 complete.

**Tests & Acceptance Criteria:**
- Resolution writes Resolution node (status=proposed) + RECOMMENDED_BY edge.
- Approval endpoint transitions status to approved/rejected + audit log.
- Execution blocked until approved; audit trail complete.
- Pytest: resolution + approval tests pass.

**Risks:** Concurrency between approval and execution — use idempotency keys + state checks.

**Git Checkpoint:** `m6-resolution-approval` — tagged, green CI.

---

## Milestone M7 — Communication Agent & Incident Report

**Objective:** Implement final report generation and lessons learned storage.

**Features:**
- Communication Agent: query full incident subgraph from Relate; compose summary + technical report via LLM.
- Write Lesson node + LEARNED_FROM edge; APPLIES_TO edges to services.
- Store final report in SQLite; mark incident resolved.
- Endpoint: `POST /incidents/{id}/report`, `GET /incidents/{id}/report`.

**Files/Modules Expected:**
- `backend/app/agents/communication.py`
- `backend/app/api/reports.py`
- `backend/app/services/report.py`
- `backend/tests/test_communication.py`, `backend/tests/test_reports.py`

**Dependencies:** M6 complete.

**Tests & Acceptance Criteria:**
- Report generated from graph data; contains timeline, root cause, resolution, lessons.
- Lesson node persisted in Relate with LEARNED_FROM edge.
- Incident marked resolved in SQLite + Relate.
- Pytest: communication + report tests pass.

**Risks:** LLM report quality — template fallback if generation fails.

**Git Checkpoint:** `m7-communication-report` — tagged, green CI.

---

## Milestone M8 — Frontend Dashboard (MVP Views)

**Objective:** Build the enterprise incident response dashboard using Impeccable design guidance.

**Features:**
- Incident overview (active/resolved counts, severity distribution).
- Active and resolved incident lists with severity/status badges.
- Agent activity and execution status per incident.
- Investigation timeline view.
- RCA view with evidence and confidence.
- Resolution recommendations + human approval interface (approve/reject).
- Historical incident search.
- Graph knowledge visualization (Relate graph inspection).
- Incident reports view.

**Files/Modules Expected:**
- `frontend/src/` (React + TS + Vite)
- Pages/components: Dashboard, IncidentList, IncidentDetail, Timeline, RCA, Approval, GraphView, Reports.
- API client layer calling FastAPI backend.
- Impeccable-informed design tokens/layout.

**Dependencies:** M7 complete (backend API ready). Impeccable skill invoked for design.

**Tests & Acceptance Criteria:**
- Frontend builds (`npm run build`) without errors.
- Dashboard lists incidents fetched from backend.
- Approval UI calls backend approve/reject endpoints.
- Graph view renders Relate nodes/edges.
- Frontend tests (Vitest/RTL) pass on core components.

**Risks:** Graph visualization complexity — use a lightweight library (React Flow / cytoscape / vis-network) or simple SVG; keep scope small for hackathon.

**Git Checkpoint:** `m8-frontend-dashboard` — tagged, green CI.

---

## Milestone M9 — MVP Demo Scenario & E2E Validation

**Objective:** Run the complete simulated e-commerce incident end-to-end and validate all success criteria.

**Features:**
- Simulated e-commerce environment: Payment Service DB failure, Orders Service depends on Payment, recent deployment as evidence.
- Run full pipeline: detection → triage → investigation → RCA → resolution → human approval → simulated recovery → communication → report → lessons in Relate.
- Verify Relate graph is connected and inspectable (incident → services → deployment → evidence → root cause → resolution → lesson).
- Verify graph persists across backend restart.
- Demo script + recorded walkthrough.

**Files/Modules Expected:**
- `scripts/run_mvp_demo.py` (orchestrates the full scenario)
- `scripts/simulate_ecommerce.py` (simulated Payment/Orders services + deployment)
- `DEMO.md` (demo steps and success criteria)
- E2E test: `backend/tests/test_e2e_mvp.py`

**Dependencies:** M8 complete.

**Tests & Acceptance Criteria:**
- All five agents execute and collaborate via shared graph context.
- Relate contains connected nodes/edges for the full scenario.
- RCA identifies a plausible root cause with evidence + confidence.
- Human approval gate blocks execution until approved.
- Final incident report generated; Lesson stored in Relate.
- Graph survives backend restart.
- Judges can inspect the stored graph.

**Risks:** LLM nondeterminism may vary root cause — acceptable as long as evidence-based and explained.

**Git Checkpoint:** `m9-mvp-demo-complete` — tagged, green CI. **Final hackathon milestone.**

---

## Milestone M10 — Hardening & Polish (Post-MVP, Optional)

**Objective:** Reliability, security, and production-readiness improvements.

**Features:**
- Circuit breaker + rate-limit handling for OpenRouter.
- Retry with jitter across all LLM calls.
- API auth enforcement (API keys) on all endpoints.
- Expanded audit logging.
- Frontend polish (Impeccable refine pass).
- Additional tests; performance baseline.

**Dependencies:** M9 complete.

**Git Checkpoint:** `m10-hardening` — optional.

---

## Git Strategy

- `main` branch: protected; all milestones merged via PR.
- Each milestone: feature branch `m<N>-<name>` → PR → tag `m<N>-<name>`.
- Tags mark shippable, green-CI checkpoints for rollback/demo purposes.
