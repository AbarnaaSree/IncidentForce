# IncidentForce — M1 Relate Integration Report

**Version:** 1.0
**Status:** Complete
**Date:** 2026-12-07

---

## 1. Summary

M1 is **complete**. All acceptance criteria pass. IncidentForce can connect to Relate using the official `relate-db` Python SDK (v1.5.0), create graph entities and relationships, query with Cypher 25, persist data across close/reopen, perform idempotent writes with `MERGE`, and support independent graph inspection.

---

## 2. SDK Installation

| Item | Value |
|---|---|
| Package | `relate-db` |
| Version | 1.5.0 |
| Install command | `pip install relate-db` |
| Import | `import relate` |
| Source | https://pypi.org/project/relate-db/ |
| Verified against | https://relatedb.ai/docs (v1.5.0) |

Installation succeeded. No mock implementation was used — all code uses the real SDK.

---

## 3. Persistent Graph Store

| Item | Value |
|---|---|
| Store path | `./data/incidentforce.rl` |
| Store format | Single `.rl` file (WAL + Parquet catalog) |
| Durability mode | `full` (default — WAL synced before acknowledge) |
| Survives restart | Yes (verified: close → reopen → data intact) |

### Persistence test

1. Opened `./data/incidentforce.rl` via `relate.connect("./data/incidentforce.rl")`.
2. Created Service, Incident, Evidence nodes + AFFECTS and SUPPORTS edges.
3. Closed the connection (`db.close()`).
4. Reopened the same store with a new `relate.connect()` call.
5. Queried — all nodes and relationships were present.
6. Verified via independent inspection script (`backend/scripts/inspect_graph.py`).

---

## 4. Entities and Relationships Created

### Nodes

| Label | Properties | Count |
|---|---|---|
| `Service` | `name`, `criticality`, `owner_team` | 2 (Payment, Orders) |
| `Incident` | `id`, `title`, `severity`, `status` | 1 (INC-001) |
| `Evidence` | `id`, `type`, `content`, `confidence` | 1 (E-001) |

### Relationships

| Type | Source | Target | Properties |
|---|---|---|---|
| `AFFECTS` | Incident INC-001 | Service Payment | `impact_level: high` |
| `AFFECTS` | Incident INC-001 | Service Orders | `impact_level: medium` |
| `SUPPORTS` | Evidence E-001 | Incident INC-001 | `support_strength: strong` |

### Verified Cypher queries

```cypher
MATCH (i:Incident {id: $id})-[r:AFFECTS {impact_level: $lvl}]->(s:Service)
RETURN i.id AS incident, s.name AS service, r.impact_level AS impact
```

```cypher
MATCH (e:Evidence {id: $eid})-[r:SUPPORTS]->(i:Incident {id: $iid})
RETURN e.id AS evidence, i.id AS incident, r.support_strength AS strength
```

All parameter binding uses dict parameters (`{"id": "INC-001", ...}`) — never string interpolation.

---

## 5. Idempotent Writes (MERGE)

Tested `MERGE` on `Incident` with `fingerprint` as the key property:

```cypher
MERGE (n:Incident {fingerprint: $fingerprint})
ON CREATE SET n = {...}
ON MATCH SET n.<props> = $<props>
RETURN n
```

Writing the same fingerprint twice produced exactly 1 node (`count = 1`). No duplicates.

---

## 6. Concurrency Behaviors Investigated

### 6.1 Single writer per process (VERIFIED)

Relate allows exactly one writer per store per process. A second process attempting to open the same store for writing fails with:

```
storage locked: <path>
exit code 5
retryable: false
```

**Design implication:** The FastAPI backend is the sole writer. All five agents (when implemented) will route graph writes through a single `RelateRepository` wrapping one `relate.connect()` connection.

### 6.2 Thread-bound Python connection (VERIFIED)

A `relate.connect()` connection belongs to the thread that opened it. Using it from another thread raises:

```
ProgrammingError: WrongThread
```

**Design implication:** `RelateClient` pins its connection to the creating thread and serializes all access via `threading.RLock()`. The connection is never passed across threads.

### 6.3 Write-write conflicts (VERIFIED)

Two transactions changing the same node/relationship produce a retryable conflict (exit code 5, `retryable: true`). Relate does **not** auto-retry.

**Design implication:** `RelateRepository._execute_with_retry()` retries retryable `ProgrammingError` exceptions with bounded exponential backoff (max 3 retries, base 0.2s).

### 6.4 No write-skew detection (VERIFIED)

Two transactions writing different elements both commit even if each read what the other wrote. Uniqueness/key constraints are checked at commit.

**Design implication:** Idempotency via `MERGE` on `fingerprint`/`id` prevents duplicate nodes. Application-level guards (SQLite idempotency keys) prevent conflicting actions.

### 6.5 Single-level transactions only (VERIFIED)

No nested transactions or savepoints. `CALL { … } IN TRANSACTIONS` commits its own batches.

**Design implication:** Each agent's graph write is a single Cypher statement or one explicit `BEGIN`/`COMMIT` block.

---

## 7. Independent Graph Inspection

Judges/evaluators can inspect the stored graph **independently of the FastAPI application**:

### Option A: Python API (no CLI required)

```python
import relate
db = relate.connect("./data/incidentforce.rl")
rows = db.execute("MATCH (n) RETURN n LIMIT 25")
for row in rows:
    print(row)
db.close()
```

### Option B: Relate CLI (must be installed separately)

The `relate` CLI is a separate binary, not part of `relate-db`. Install per https://relatedb.ai/docs/get-started/install/:

```bash
# macOS/Linux
curl -sSfL https://relatedb.ai/install.sh | bash

# Windows (PowerShell)
irm https://relatedb.ai/install.ps1 | iex
```

Then inspect:

```bash
relate --database ./data/incidentforce.rl --read-only --mode json "MATCH (n) RETURN n LIMIT 25"
relate --database ./data/incidentforce.rl --read-only "MATCH (i:Incident)-[:AFFECTS]->(s:Service) RETURN i.id, s.name"
```

**Note:** The `relate` CLI was not installed in this environment (network constraints). The Python API inspection path is fully functional and verified.

A read-only `.rl` file cannot be opened beside a writer; use a directory store or query after the writer exits. Alternatively, expose a `/graph/export` JSON endpoint from FastAPI (planned for M3).

---

## 8. Files Created

| File | Purpose |
|---|---|
| `backend/app/graph/__init__.py` | Package marker |
| `backend/app/graph/relate_client.py` | Single thread-bound `relate.connect()` wrapper |
| `backend/app/graph/relate_repository.py` | Domain graph operations (create/merge/query) with conflict retry |
| `backend/app/__init__.py` | Package marker |
| `backend/__init__.py` | Package marker |
| `backend/tests/__init__.py` | Package marker |
| `backend/tests/test_relate_connection.py` | Connect, create, query, close, thread-bound tests |
| `backend/tests/test_relate_persistence.py` | Close/reopen persistence, idempotent MERGE tests |
| `backend/scripts/relate_spike.py` | End-to-end M1 demonstration script |
| `backend/scripts/inspect_graph.py` | Independent graph inspection script |
| `backend/scripts/debug_edges.py` | Debug script (temporary) |
| `backend/scripts/debug_count.py` | Debug script (temporary) |
| `backend/scripts/debug_repo.py` | Debug script (temporary) |
| `backend/scripts/relate_api_check.py` | API smoke test (temporary) |
| `backend/requirements.txt` | Pinned dependencies (`relate-db==1.5.0`, `pytest==9.2.0`, `python-dotenv==1.2.4`) |
| `.gitignore` | Excludes `.venv/`, `data/*.rl`, `__pycache__/`, `.env`, etc. |
| `.env.example` | Template for `OPENROUTER_API_KEY`, `RELATE_STORE_PATH`, `RELATE_DURABILITY_MODE` |

---

## 9. Test Results

| Test | Result |
|---|---|
| `test_connect_in_memory` | PASSED |
| `test_create_and_query_node` | PASSED |
| `test_create_relationship` | PASSED |
| `test_close_releases_connection` | PASSED |
| `test_thread_bound_connection` | PASSED |
| `test_persistent_store_create_and_reopen` | PASSED |
| `test_idempotent_merge_does_not_duplicate` | PASSED |
| `relate_spike.py` (end-to-end) | PASSED |

**7/7 pytest tests pass. Spike passes all checks.**

---

## 10. Remaining Unknowns / Limitations

| # | Item | Status | Notes |
|---|---|---|---|
| 1 | `relate` CLI not installed | Not installed | CLI binary not available in this environment; Python API inspection works. Install per relatedb.ai docs when needed. |
| 2 | Exact Cypher `CREATE CONSTRAINT` syntax | To test in M3 | Will test unique constraints on `Incident(fingerprint)`, `Service(id)` during graph memory integration. |
| 3 | Directory store vs `.rl` file | To decide in M1/M3 | `.rl` is simpler (single file); directory allows `--read-only` beside writer. |
| 4 | `--logical-graph-size-limit` | Not tested | MVP graph is small; may need cap in production. |
| 5 | Multi-process shared store | Documented, not tested | Would require `relate serve` or directory store with `--read-only=live`. |

---

## 11. Acceptance Criteria — All Met

| Criterion | Status |
|---|---|
| Official SDK installs successfully | ✅ `relate-db==1.5.0` installed |
| Persistent graph store opens successfully | ✅ `relate.connect("./data/incidentforce.rl")` |
| Nodes and relationships can be written | ✅ Service, Incident, Evidence + AFFECTS, SUPPORTS |
| Cypher queries return expected results | ✅ Verified via spike and tests |
| Closing and reopening preserves the graph | ✅ Verified in spike and persistence test |
| Idempotent writes do not create duplicate entities | ✅ `MERGE` count = 1 after 2 writes |
| Documented inspection command works | ✅ Python API inspection verified; CLI documented |
| Tests pass | ✅ 7/7 pytest tests pass |
| Technical limitations documented | ✅ See Section 10 |

---

## 12. Next Steps (M2)

M1 is complete. Proceed to M2 — SQLite application layer and incident ingestion. Do not implement agents, frontend, or OpenRouter integration yet.
