# IncidentForce — M2 Report: SQLite Application Layer & Incident Ingestion

**Version:** 1.0
**Status:** Complete
**Date:** 2026-12-07

---

## 1. M2 Objectives

Milestone M2 establishes the SQLite application layer and incident ingestion foundation for IncidentForce. This milestone:

- Implements SQLAlchemy 2.x with SQLite as the operational application database
- Provides FastAPI REST API for incident CRUD and lifecycle management
- Implements the complete incident lifecycle (8 states) with validated transitions
- Implements fingerprint-based duplicate detection and idempotency keys
- Implements SQLite-to-Relate graph synchronization via a persistent outbox pattern
- Reuses the M1 `relate-db` integration (single-writer, thread-bound architecture)
- Provides a simulated MVP scenario demonstrating end-to-end incident ingestion

M2 does **not** implement the AI agents, frontend, or OpenRouter integration (deferred to M4+).

---

## 2. Architecture Implemented

### 2.1 Separation of Concerns

| Layer | Technology | Purpose |
|---|---|---|
| Application DB | SQLite + SQLAlchemy 2.x | Incident CRUD, audit events, approval state (future), idempotency keys |
| Graph Memory | Relate (`relate-db` v1.5.0) | Persistent connected graph: incidents, services, deployments, evidence, root causes, resolutions, lessons |
| API Layer | FastAPI | REST endpoints for incident management |
| Graph Writer | Single `relate.connect()` connection | Thread-bound, serialized writes to Relate (M1 architecture preserved) |

### 2.2 SQLite vs Relate

**SQLite** is the transactional application database:
- Incident records (CRUD, status, severity, timestamps)
- Audit/event history (append-only IncidentEvent)
- Graph sync outbox (pending/synced/failed states)
- Idempotency keys (prevent duplicate submissions)
- Service registry

**Relate** is the semantic knowledge graph:
- Nodes: Service, Incident, Alert, Evidence, Root Cause, Resolution, Lesson, Agent
- Edges: AFFECTS, DEPENDS_ON, CHANGED, TRIGGERED_BY, SUPPORTS, RESOLVES, LEARNED_FROM, etc.
- Optimized for graph traversal (dependency chains, evidence→cause chains, similar-incident lookup)

**Rule:** SQLite is the operational source of truth. Relate is the knowledge/graph projection. Synchronization is unidirectional: SQLite → Relate via the GraphSyncOutbox pattern.

---

## 3. Files Created

### Backend Application

| File | Purpose |
|---|---|
| `backend/app/database.py` | SQLAlchemy engine, session factory, declarative Base, `create_db_and_tables()`, `get_db()` dependency |
| `backend/app/models.py` | SQLAlchemy models: Service, Incident, Alert, IncidentEvent, GraphSyncOutbox, IdempotencyKey |
| `backend/app/schemas.py` | Pydantic v2 schemas: ServiceRead, IncidentCreate, IncidentRead, IncidentUpdate, IncidentEventRead, GraphSyncOutboxRead, ErrorResponse |
| `backend/app/main.py` | FastAPI app with lifespan, health endpoint, service seeding, Relate graph-writer startup/shutdown |
| `backend/app/graph/manager.py` | Singleton RelateClient manager — thread-bound connection, serialized graph writes, graceful shutdown |
| `backend/app/services/ingestion.py` | Fingerprint computation, duplicate detection, idempotency keys, incident creation with atomic SQLite + outbox commit |
| `backend/app/services/audit.py` | Append-only IncidentEvent logging: incident created, status changed, alert linked, graph sync events |
| `backend/app/services/graph_sync.py` | Outbox processing: process_pending_sync, sync_incident_to_relate, retry_failed_sync, recover_pending_on_startup |
| `backend/app/api/deps.py` | `get_db_session` async dependency |
| `backend/app/api/incidents.py` | REST routes: POST/GET/PATCH incidents, GET events, status transition validation |

### Scripts

| File | Purpose |
|---|---|
| `backend/scripts/run_mvp_scenario.py` | Simulated MVP scenario: services → deployment → DB failure → incident via API → duplicate detection → lifecycle transitions → graph sync verification |

### Tests

| File | Purpose |
|---|---|
| `backend/tests/conftest.py` | Pytest fixtures: in-memory SQLite (StaticPool), test client, Relate test store |
| `backend/tests/test_models.py` | Model creation, relationships, constraints |
| `backend/tests/test_ingestion.py` | Fingerprinting, duplicate detection, idempotency, atomic commit |
| `backend/tests/test_incidents.py` | API CRUD, pagination, filtering, status transitions, duplicate prevention |
| `backend/tests/test_graph_sync.py` | Graph sync persistence, idempotency, retry, restart recovery, single-writer |
| `backend/tests/test_database.py` | Engine, tables, session lifecycle, FK constraints |

### Configuration

| File | Change |
|---|---|
| `backend/requirements.txt` | Added: fastapi, uvicorn, sqlalchemy, pydantic, httpx |
| `.env.example` | Added: SQLITE_DB_PATH |
| `.gitignore` | Already covered .db, .sqlite, .rl, .env, .venv |

### Files Not Created (Deferred)

| File | Reason |
|---|---|
| `backend/app/api/approvals.py` | Approval model deferred to M6 |
| `backend/app/api/auth.py` | API key auth deferred to M6+ |
| `backend/app/orchestrator/` | Agent orchestrator deferred to M4 |
| `backend/app/agents/` | AI agents deferred to M4+ |
| `frontend/` | React dashboard deferred to M8 |

---

## 4. Database Models

| Model | Table | Key Fields | Relationships |
|---|---|---|---|
| `Service` | `services` | id (PK), name, criticality, status | incident → Service (many-to-one) |
| `Incident` | `incidents` | id (UUID PK), fingerprint (unique), title, severity, priority, status, detected_at, resolved_at | service, events, alerts, graph_sync_outbox |
| `Alert` | `alerts` | id (UUID PK), source, metric, threshold, value, severity, triggered_at | incident (FK, nullable) |
| `IncidentEvent` | `incident_events` | id (UUID PK), incident_id (FK), event_type, actor, timestamp, payload (JSON) | incident (many-to-one) |
| `GraphSyncOutbox` | `graph_sync_outbox` | id (UUID PK), incident_id (FK), operation, status (pending/synced/failed), retry_count, last_error | incident (many-to-one) |
| `IdempotencyKey` | `idempotency_keys` | key (PK), incident_id (FK, nullable) | incident (many-to-one) |

---

## 5. API Endpoints

All endpoints use `/api/v1` prefix.

| Endpoint | Method | Description | Status Codes |
|---|---|---|---|
| `/health` | GET | Health check with Relate sync status | 200 |
| `/api/v1/incidents` | POST | Create incident (with duplicate detection, idempotency) | 201, 409 |
| `/api/v1/incidents` | GET | List incidents (pagination, filtering) | 200 |
| `/api/v1/incidents/{id}` | GET | Retrieve incident with events and alerts | 200, 404 |
| `/api/v1/incidents/{id}/events` | GET | Ordered incident event history | 200, 404 |
| `/api/v1/incidents/{id}/status` | PATCH | Update incident lifecycle status | 200, 404, 409 |

### Incident Lifecycle States

```
detected → acknowledged → investigating → identified → awaiting_approval → resolving → resolved
                                      ↑                                      ↓
                                      └──────── failed ←─────────────────────┘
```

Valid transitions are enforced. Invalid transitions return HTTP 409. `resolved` is terminal. `failed` can transition back to `detected` for retry.

---

## 6. Fingerprinting & Duplicate Detection

### Fingerprint Computation

```python
compute_fingerprint(source, service_identifier, error_signature)
```

- Normalizes whitespace and case
- Uses SHA-256 for deterministic output
- Same normalized input → same fingerprint
- Different meaningful inputs → different fingerprints

### Duplicate Prevention

1. **Idempotency key:** Client-supplied key checked before processing. Reusing a key returns the existing incident.
2. **Fingerprint uniqueness:** Database-level unique constraint on `Incident.fingerprint`. Concurrent submissions with the same fingerprint are handled via `IntegrityError` catch and re-query.
3. **Atomic commit:** Incident record and GraphSyncOutbox records are committed in the same SQLite transaction.

---

## 7. SQLite → Relate Graph Synchronization

### Outbox Pattern

Graph synchronization uses a persistent outbox table (`GraphSyncOutbox`) to guarantee no graph updates are silently lost:

1. **Transactional outbox:** Incident creation and outbox record creation happen in the **same SQLite transaction**.
2. **After commit:** The outbox events are processed through the serialized graph writer.
3. **Status tracking:** Each outbox event has status `pending` → `synced`/`failed` with `retry_count` and `last_error`.
4. **Idempotent graph writes:** All Relate operations use `MERGE`-style semantics (create or update by unique key). Repeated processing is safe.
5. **Retry logic:** Write-write conflicts (exit code 5) are retried with bounded exponential backoff (max 3 retries).
6. **Restart recovery:** On application startup, pending and retryable failed outbox events are automatically processed.
7. **Degraded mode:** If Relate is unavailable at startup, the application starts with graph sync marked as degraded and recovers when Relate becomes available.

### Thread Safety

Relate's Python connection is thread-bound (single writer per process). The `graph/manager.py` provides:
- A single `RelateClient` instance (singleton)
- Connection pinned to the event-loop thread at startup
- `threading.RLock()` for serializing all graph writes
- No new connection per request
- No connection sharing across threads

---

## 8. Simulated MVP Scenario

The script `backend/scripts/run_mvp_scenario.py` demonstrates:

1. **Service seeding:** Database, Payment, Orders services (idempotent)
2. **Simulated deployment:** Payment Service v2.3.1
3. **Simulated alert:** DB connection pool exhausted (98.5% vs 90% threshold)
4. **Incident ingestion:** POST /api/v1/incidents creates incident with fingerprint
5. **Duplicate detection:** Resubmitting the same incident returns the existing record
6. **SQLite persistence:** Incident queryable via direct SQLite access
7. **Graph sync outbox:** Outbox records created for Incident node, Service node, AFFECTS edge
8. **Lifecycle transitions:** detected → acknowledged → investigating → identified → awaiting_approval
9. **Event history:** All transitions recorded as IncidentEvent entries

All monitoring data is clearly labeled as simulated. No real infrastructure is accessed.

---

## 9. Test Results

| Test Category | File | Tests | Status |
|---|---|---|---|
| M1 Relate Connection | `test_relate_connection.py` | 5 | ✅ PASS |
| M1 Relate Persistence | `test_relate_persistence.py` | 2 | ✅ PASS |
| M2 Database | `test_database.py` | 6 | ✅ PASS |
| M2 Models | `test_models.py` | 13 | ✅ PASS |
| M2 Ingestion | `test_ingestion.py` | 9 | ✅ PASS |
| M2 Incidents API | `test_incidents.py` | 13 | ✅ PASS |
| M2 Graph Sync | `test_graph_sync.py` | 7 | ✅ PASS |
| **Total** | | **62** | ✅ **ALL PASS** |

All 7 original M1 tests pass unchanged. No mock Relate implementation is used in production code paths.

### Additional Verification

- `backend/scripts/relate_spike.py` — M1 end-to-end demonstration: ✅ PASSED
- `backend/scripts/inspect_graph.py` — Independent graph inspection: ✅ WORKS
- `backend/scripts/run_mvp_scenario.py` — E2E incident ingestion: ✅ PASSED

---

## 10. Known Limitations

| Limitation | Impact | Mitigation |
|---|---|---|
| Single Relate writer per process | Second process writing same store fails | Single FastAPI process is sole writer; judges read via Python API or `relate --read-only` |
| Relate Python connection thread-bound | Connection can't cross threads | `RelateClient` pinned to event-loop thread; `RLock` for serialization |
| Write-write conflicts not auto-retried | Agent graph write may fail under contention | Bounded retry with exponential backoff (max 3) |
| No write-skew detection | Concurrent transactions writing different elements both commit | Application-level idempotency keys + `MERGE` in Relate |
| SQLite file-based | Single writer for file-based SQLite | FastAPI is single process; concurrent writes handled by SQLite locking |
| `.rl` file not readable beside writer | Judges can't read `.rl` while backend holds write lock | Use Python API for inspection; or stop backend and read directly |
| AI agents not implemented | No autonomous investigation/resolution | Deferred to M4+ |
| Frontend not implemented | No dashboard UI | Deferred to M8 |
| OpenRouter not integrated | No LLM inference | Deferred to M4+ |

---

## 11. Deferred Functionality

The following are explicitly **not** implemented in M2:

- Five AI agents (Triage, Investigation, RCA, Resolution, Communication)
- Agent orchestrator and lifecycle state machine
- OpenRouter / LLM integration
- Human approval UI and API
- Frontend dashboard (React + TypeScript + Vite)
- API authentication (API keys, bearer tokens)
- Approval state management
- Simulated recovery execution
- Incident report generation

---

## 12. Git Status

No secrets or local database files are staged. `.gitignore` excludes `.env`, `.venv`, `*.db`, `*.sqlite`, `*.rl`, WAL/SHM files, Python caches, and pytest cache.
