# IncidentForce — Technical Decisions

**Version:** 1.0 (MVP)
**Status:** Draft — pre-implementation

---

## 1. Technology Choices & Rationale

| Decision | Choice | Rationale |
|---|---|---|
| Backend language/framework | Python + FastAPI | Team familiarity; async support for concurrent agents; rich AI/ecosystem; FastAPI auto-generates OpenAPI docs. |
| Graph memory | Relate (`relate-db` Python package, v1.5.0) | Mandatory per product vision; embedded Cypher graph database; single `.rl` file or directory; `db.execute(cypher, parameters)`; durable WAL + Parquet checkpoints |
| AI model access | OpenRouter (free model) | Single access point to many models; free tier minimizes hackathon cost; easy model swapping. |
| Frontend | React + TypeScript + Vite | Modern, type-safe, fast build; widely known; Impeccable-compatible design workflow. |
| Application DB | SQLite | Zero-operational-overhead; file-based; sufficient for incident records, audit logs, approval state; separate from Relate. |
| Testing | Pytest + Vitest/RTL/Playwright | Python standard; frontend tooling aligned with Vite/React. |
| Version control | Git + GitHub | Standard; supports tags/checkpoints per roadmap. |
| Secrets | Environment variables | No secrets in repo; never logged. |

---

## 2. Why SQLite and Relate Are Separate

**SQLite** is the **operational source of truth**: incident CRUD, severity/status, audit logs, human approval state, API auth, orchestration state, idempotency keys. It is relational, strongly consistent, and optimized for transactional reads/writes.

**Relate** is the **semantic knowledge graph**: nodes and edges representing incidents, services, deployments, evidence, root causes, resolutions, and lessons. It is optimized for graph traversal (dependency chains, evidence→cause chains, similar-incident lookup) and knowledge accumulation across incidents.

**They do not serve the same purpose.** SQLite answers "what is the status of incident X?" Relate answers "what services does this incident affect, what evidence supports the root cause, and what similar incidents were resolved how?" Graph storage does **not** automatically solve concurrency or task coordination — that remains in the orchestration layer + SQLite.

---

## 3. Key Trade-Offs

| Trade-Off | Decision | Consequence |
|---|---|---|
| Monolith vs microservices | Monolithic FastAPI backend | Simpler deployment, no network boundaries, easier hackathon delivery; less scalable long-term (acceptable for MVP). |
| Real vs simulated recovery | Simulated recovery | Safe for demo; no risk of damaging real infrastructure; clearly labeled as simulation. |
| Real-time (WebSockets) vs polling | Polling dashboard | Simpler backend/frontend; acceptable for incident response where near-real-time (seconds) is sufficient. |
| Relate SDK vs mock-first | Real `relate-db` SDK, adapter-wrapped | SDK verified (v1.5.0); repository adapter isolates SDK behind a stable interface; no mock needed in production code (mock only in unit tests) |
| OpenRouter free vs paid model | Free model initially | Cost-zero for hackathon; lower quality/slower than paid; acceptable for MVP. |

---

## 4. Assumptions

1. Relate Python package `relate-db` (v1.5.0) is installed via `pip install relate-db`; imported as `import relate`. **Verified** against official docs and GitHub repo.
2. `relate.connect(path)` with a `.rl` file or directory provides durable persistence across restarts (WAL + Parquet checkpoints, `full` durability). **Verified**.
3. `db.execute(cypher, parameters)` with dict parameter binding is the primary write/query API. **Verified**.
4. One FastAPI process is the sole writer to the Relate store; all agents serialize graph writes through `RelateRepository`. Required by Relate's single-writer-per-process constraint. **Verified**.
5. OpenRouter free model is available and rate-limit-tolerant enough for the demo.
6. The simulated e-commerce environment (Payment Service, Orders Service, deployment) can be represented in-memory or via simple scripts without real infrastructure.
7. Human approval is a UI action in the dashboard; no external ticketing integration (Jira/ServiceNow) in MVP.
8. Agents share context via Relate + SQLite; no separate message bus (Kafka/RabbitMQ) needed for MVP.

---

## 5. Unresolved Questions & Uncertainties

| # | Question | Status | Owner / Next Step |
|---|---|---|---|
| 1 | Exact Cypher index/constraint syntax for `Incident(fingerprint)` uniqueness (verified openCypher-compatible but to be tested) | **To test in M1** | Test `CREATE CONSTRAINT` in Relate spike. |
| 2 | Which OpenRouter free model to use (name, context window, rate limits)? | Unresolved | Select during M1 spike. |
| 3 | Confidence threshold for RCA to proceed to Resolution? | Unresolved | Propose 0.4; tune in M5. |
| 4 | Which actions are "sensitive" requiring human approval? | Unresolved | Configurable list; defaults: restart DB, scale infra, deploy rollback. |
| 5 | Graph visualization library for frontend (React Flow / cytoscape / vis-network)? | Unresolved | Select during M8; keep lightweight. |
| 6 | Directory store vs `.rl` file for dev: directory allows read-only beside writer; `.rl` is simpler single file. | Unresolved | Decide in M1; `.rl` preferred for simplicity, directory if judges need live read beside writer. |

---

## 6. Relate Verification Status (Verified)

**Relate is confirmed as a real, documented product.** All Relate integration details in this specification are verified against official sources:

- **Website:** https://relatedb.ai/
- **Documentation:** https://relatedb.ai/docs (verified v1.5.0)
- **GitHub:** https://github.com/relatedb/relate (Apache-2.0, 758+ stars)
- **Neo4j Labs page:** https://neo4j.com/labs/genai-ecosystem/relate/
- **Python package:** `relate-db` on PyPI, imported as `import relate`
- **API:** `relate.connect(":memory:")` or `relate.connect("./store.rl")`; `db.execute(cypher, {"param": value})`
- **Persistence:** `.rl` file or directory; WAL + Parquet checkpoints; `full` durability default
- **Concurrency:** One writer per process; write-write conflicts retryable (exit 5); Python connection thread-bound; single-level transactions

**Previously marked "unverified" items are now verified.** No mock-only Relate implementation is needed in production code.

---

## 7. Technical Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Relate single-writer-per-process limits multi-process access | Medium | High | Single FastAPI process is sole writer; judges read via `/graph/export` endpoint or `relate serve --read-only=live` beside directory store; or read after backend stops. |
| Relate write-write conflicts under concurrent agent writes | Medium | Medium | Orchestrator retries retryable conflicts with exponential backoff; serialize all graph writes through `RelateRepository`. |
| Relate Python connection thread-bound (`WrongThread`) | Medium | Medium | `RelateRepository` pins connection to event-loop thread; never passes `db` across threads; use asyncio lock for serialization. |
| Relate no write-skew detection | Medium | Medium | Application guards read/write dependencies via idempotency keys in SQLite; `MERGE` for idempotent node creation. |
| OpenRouter free model rate-limited during demo | Medium | Medium | Cache LLM responses where safe; retry with jitter + backoff; select a high-availability free model. |
| LLM nondeterminism (varying root cause/report) | High | Low/Medium | Require evidence citations + confidence; demo acceptability based on explainability, not exact answer. |
| Agent failure mid-pipeline | Medium | Medium | Bounded retries; orchestrator state machine; failed agent does not block independent agents; fallback outputs. |
| Duplicate incidents | Medium | Medium | Fingerprint/hash dedup in ingestion; `MERGE` idempotency on graph writes. |
| Human approval not recorded before execution | Low | High | Approval state in SQLite checked by orchestrator before any resolution execution; audit log. |
| Secrets leaked in logs | Low | High | Env vars only; scrub prompts/responses; never log keys. |
| Frontend graph visualization too complex | Medium | Medium | Lightweight library or simple SVG; keep scope small for hackathon. |
| SQLite write contention under async FastAPI | Low | Medium | Single writer with asyncio lock or aiosqlite; keep writes short. |
| Relate graph exceeds process memory | Low | Medium | MVP graph is small; monitor size; cap with `--logical-graph-size-limit` if needed. |