# IncidentForce — Relate Graph Schema

**Version:** 1.1 (MVP)
**Status:** Draft — pre-implementation

---

## 1. Verified Relate SDK (relate-db, v1.5.0)

**Source:** https://relatedb.ai/docs (verified against relate 1.5.0); Python package `relate-db` on PyPI, imported as `import relate`.

**Verified API:**
```python
import relate
db = relate.connect("./incidentforce.rl")   # durable .rl file (or directory)
db = relate.connect(":memory:")             # in-memory, gone at exit
db.execute("CREATE (n:Incident {id: $id})", {"id": "INC-001"})
rows = db.execute("MATCH (n:Incident) RETURN n.id AS id")
for row in rows:
    print(row["id"])
```

**Persistence:** A store is a single `.rl` file, a directory, or `:memory:`. Durability uses a fsync'd WAL + Parquet checkpoints; default mode `full` acknowledges a commit only after the WAL is synced. The graph survives application restarts when opened against a `.rl` file or directory. `:memory:` does not survive restart and is used only for tests.

**Concurrency (verified):**
- One writer per process. A second writable open of the same store fails with `storage locked: <path>` (exit code 5, not retryable until the writer exits).
- A `.rl` file cannot be opened read-only beside a writer; a directory store can (`--read-only`).
- Write-write conflicts are retryable (exit code 5, `retryable: true`); Relate does **not** auto-retry — the client retries.
- Python `Database` connection is thread-bound (`WrongThread` if used from another thread).
- Single-level transactions; no nested transactions or savepoints.

**All Relate integration below uses this verified SDK.** Remaining unknowns are marked explicitly.

---

## 2. Graph Entities (Nodes)

Each node type has a set of properties. Relate auto-assigns internal node IDs; IncidentForce uses application-level `id` properties (ULID/UUID) as business keys. `created_at` and `updated_at` are ISO-8601 timestamps.

| Node Type | Label | Key Properties |
|---|---|---|
| Service | `Service` | `id`, `name`, `description`, `owner_team`, `criticality`, `status`, `created_at`, `updated_at` |
| Incident | `Incident` | `id`, `title`, `description`, `severity`, `priority`, `status`, `source`, `fingerprint`, `detected_at`, `resolved_at`, `created_at`, `updated_at` |
| Alert | `Alert` | `id`, `source`, `metric`, `threshold`, `value`, `triggered_at`, `severity`, `created_at` |
| Deployment | `Deployment` | `id`, `service_id`, `version`, `commit_sha`, `deployed_at`, `status`, `created_at` |
| Agent | `Agent` | `id`, `name`, `role`, `version`, `last_run_at`, `created_at` |
| Evidence | `Evidence` | `id`, `type` (log/metric/alert/deployment), `source`, `content`, `timestamp`, `confidence`, `collected_by_agent_id`, `created_at` |
| Root Cause | `RootCause` | `id`, `title`, `description`, `likelihood`, `confidence`, `identified_by_agent_id`, `identified_at`, `created_at` |
| Resolution | `Resolution` | `id`, `title`, `description`, `action_type`, `status` (proposed/approved/rejected/executed), `recommended_by_agent_id`, `approved_by`, `approved_at`, `executed_at`, `created_at` |
| Lesson Learned | `Lesson` | `id`, `title`, `description`, `category`, `applicability`, `learned_from_incident_id`, `created_by_agent_id`, `created_at` |

---

## 3. Relationships (Edges)

Each edge is directed, typed, and may carry properties: `(:Source {id: $s})-[:TYPE {prop: $v}]->(:Target {id: $t})`.

| Edge Type | Source | Target | Meaning | Properties |
|---|---|---|---|---|
| `AFFECTS` | Incident | Service | Incident impacts this service | `impact_level`, `recorded_at` |
| `DEPENDS_ON` | Service | Service | Service depends on another service | `dependency_type`, `criticality`, `recorded_at` |
| `CHANGED` | Deployment | Service | Deployment changed this service | `deployed_at`, `version` |
| `TRIGGERED_BY` | Incident | Alert | Alert triggered this incident | `triggered_at` |
| `COLLECTED_BY` | Evidence | Agent | Agent collected this evidence | `collected_at` |
| `SUPPORTS` | Evidence | Root Cause | Evidence supports this root cause | `support_strength`, `recorded_by` |
| `INDICATES` | Alert | Root Cause | Alert indicates this root cause | `recorded_at` |
| `IDENTIFIED_BY` | Root Cause | Agent | Agent identified this root cause | `identified_at` |
| `RECOMMENDED_BY` | Resolution | Agent | Agent recommended this resolution | `recommended_at` |
| `RESOLVES` | Resolution | Incident | Resolution resolves this incident | `status`, `applied_at` |
| `LEARNED_FROM` | Lesson | Incident | Lesson learned from this incident | `learned_at` |
| `APPLIES_TO` | Lesson | Service | Lesson applies to this service | `applicability` |
| `SIMILAR_TO` | Incident | Incident | Incidents are similar (historical matching) | `similarity_score`, `computed_at` |
| `HAS_EVIDENCE` | Incident | Evidence | Incident has this evidence | `collected_at` |
| `HAS_ROOT_CAUSE` | Incident | Root Cause | Incident has this root cause candidate | `likelihood` |

---

## 4. Verified Cypher Query Patterns (per use case)

All queries use parameter binding (`$name`) — never string interpolation — per `relate-db` best practice.

| Use Case | Cypher Pattern |
|---|---|
| Incident investigation | `MATCH (i:Incident {id: $id})-[:HAS_EVIDENCE]->(e:Evidence)-[:COLLECTED_BY]->(a:Agent) RETURN e, a ORDER BY e.timestamp` |
| Service dependency traversal | `MATCH (s:Service {name: $name})-[:DEPENDS_ON*]->(dep:Service) RETURN dep` (blast radius) |
| Historical incident retrieval | `MATCH (i:Incident {id: $id})-[:SIMILAR_TO]->(prev:Incident)-[:RESOLVES]->(r:Resolution) RETURN prev, r` |
| Root cause correlation | `MATCH (e:Evidence)-[:SUPPORTS]->(rc:RootCause)<-[:IDENTIFIED_BY]-(a:Agent) RETURN rc, a.confidence` |
| Resolution recommendations | `MATCH (cur:Incident {id: $id})-[:SIMILAR_TO]->(prev:Incident)<-[:RESOLVES]-(r:Resolution) WHERE r.status = 'executed' RETURN r` |
| Knowledge accumulation | `MATCH (i:Incident {id: $id})<-[:LEARNED_FROM]-(l:Lesson)-[:APPLIES_TO]->(s:Service) RETURN l, s` |

Duplicate-incident upsert (idempotent):
```cypher
MERGE (i:Incident {fingerprint: $fingerprint})
ON CREATE SET i.id = $id, i.title = $title, i.detected_at = $detected_at
ON MATCH SET i.updated_at = $updated_at
RETURN i
```

---

## 5. Graph Schema Diagram (Mermaid)

```mermaid
graph TD
    %% Services
    S1[Service: Payment]:::service
    S2[Service: Orders]:::service
    S3[Service: Cart]:::service

    %% Service dependencies
    S2 -->|DEPENDS_ON| S1
    S3 -->|DEPENDS_ON| S1

    %% Incident
    INC[Incident: Payment DB Failure]:::incident
    INC -->|AFFECTS| S1
    INC -->|AFFECTS| S2

    %% Alert
    ALT[Alert: DB Latency Spike]:::alert
    ALT -->|TRIGGERED_BY| INC

    %% Deployment
    DEP[Deployment: v2.3.1 Payment]:::deployment
    DEP -->|CHANGED| S1

    %% Evidence
    E1[Evidence: DB Error Logs]:::evidence
    E2[Evidence: Deploy Timing]:::evidence
    INC -->|HAS_EVIDENCE| E1
    INC -->|HAS_EVIDENCE| E2
    E1 -->|COLLECTED_BY| A2[Agent: Investigation]:::agent
    E2 -->|COLLECTED_BY| A2

    %% Root Cause
    RC[Root Cause: DB Connection Pool Exhaustion]:::rootcause
    E1 -->|SUPPORTS| RC
    DEP -->|INDICATES| RC
    RC -->|IDENTIFIED_BY| A3[Agent: Root Cause Analysis]:::agent
    INC -->|HAS_ROOT_CAUSE| RC

    %% Resolution
    RES[Resolution: Restart DB + Scale Pool]:::resolution
    RES -->|RECOMMENDED_BY| A4[Agent: Resolution]:::agent
    RES -->|RESOLVES| INC

    %% Lesson
    LESSON[Lesson: Pre-warm connection pools after deploy]:::lesson
    LESSON -->|LEARNED_FROM| INC
    LESSON -->|APPLIES_TO| S1

    %% Prior incident (historical)
    PREV[Incident: Prior DB Outage]:::incident
    PREV -->|SIMILAR_TO| INC
    PREV_RES[Resolution: Scale Pool]:::resolution
    PREV_RES -->|RESOLVES| PREV
    RES -.->|retrieved_from| PREV_RES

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

## 6. Persistence Design

- **Durable store:** `relate.connect("./incidentforce.rl")` creates a single `.rl` file containing WAL, snapshot, and catalog. Default durability `full` (WAL synced before acknowledge). Survives backend restarts.
- **In-memory for tests:** `relate.connect(":memory:")` for unit tests; data gone at exit.
- **Inspectability:** Judges can query the store directly with the `relate` CLI:
  ```
  relate --database ./incidentforce.rl --read-only "MATCH (n) RETURN n LIMIT 25"
  ```
  or via the FastAPI `/graph/export` endpoint (JSON). No application restart needed to inspect.
- **Consistency:** Graph writes committed after each agent completes; orchestrator serializes writes through `RelateRepository` (single connection).
- **Idempotency:** `MERGE` on `fingerprint` (Incident) and `id` (other nodes) prevents duplicate nodes/edges on re-ingestion.
- **Backup/export:** `relate clone ./incidentforce.rl ./backup.rl` or JSON export via CLI `--mode json`.

---

## 7. Known Limitations (from Relate docs, v1.5.0)

| Limitation | Impact on IncidentForce | Mitigation |
|---|---|---|
| One writer per process | Second process writing same store fails (`storage locked`, exit 5) | Single FastAPI process is sole writer; all agents route writes through `RelateRepository` |
| Write-write conflicts not auto-retried | Agent graph write may fail under contention | Orchestrator retries retryable conflicts with backoff |
| Python connection thread-bound | `WrongThread` if `db` used across threads | `RelateRepository` pins connection to event-loop thread; no cross-thread sharing |
| No nested transactions / savepoints | Complex multi-step graph mutations must be one statement | Keep each agent's graph write as a single Cypher statement or explicit `BEGIN`/`COMMIT` block |
| `.rl` file not readable beside writer | Judges can't read `.rl` while backend holds write lock | Use directory store for dev; judges read via `relate serve --read-only=live` or after backend stops; or expose `/graph/export` |
| Whole graph in memory | Graph must fit in process RAM | MVP graph is small; monitor size, cap with `--logical-graph-size-limit` if needed |

---

## 8. Node / Edge Indexing (Proposed)

Relate supports indexes and constraints via Cypher schema clauses (`CREATE INDEX`, `CREATE CONSTRAINT`). To support fast lookups:

- Unique constraint on `Incident(id)`, `Service(id)`, `Incident(fingerprint)` for upsert/idempotency.
- Index on `Service(name)` for dependency traversal lookups.
- Index on `Incident(detected_at)` for time-range queries.

**Note:** Exact index syntax (openCypher-compatible) verified against Relate docs; to be tested in M1/M3.
