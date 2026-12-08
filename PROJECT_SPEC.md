# IncidentForce — Project Specification

**Version:** 1.1 (MVP)
**Status:** M1 & M2 Complete — M3+ Planned
**Author:** Principal Software Architect / AI Systems Engineer

---

## 1. Product Vision

IncidentForce is a graph-powered autonomous AI incident response platform that detects, investigates, understands, and helps resolve IT incidents using multiple specialized AI agents.

The central concept is that multiple AI agents collaborate through **shared, persistent graph memory powered by Relate**. Every agent can access relevant incident context, service dependencies, historical incidents, investigation evidence, previous resolutions, and lessons learned.

IncidentForce behaves like an intelligent incident response team — not a basic chatbot, monitoring dashboard, or collection of independent agents.

---

## 2. Goals & Non-Goals

### Goals
- Detect, triage, investigate, analyze, and recommend resolution for IT incidents autonomously.
- Persist all incident knowledge in a connected graph (Relate) that survives application restarts and is inspectable by judges.
- Enable five specialized agents to collaborate through shared graph memory.
- Require explicit human approval before any sensitive recovery action.
- Deliver a professional enterprise-grade incident response dashboard (React + TypeScript + Vite).
- Demonstrate a complete end-to-end incident workflow in a simulated e-commerce environment (Hackathon MVP).

### Non-Goals (MVP)
- Real production monitoring/alerting integration (PagerDuty, Datadog, etc.) — simulated only.
- Real execution of recovery actions against live infrastructure — simulated recovery only.
- Multi-tenant SaaS, RBAC beyond basic API auth, SSO.
- Distributed microservices architecture — single monolithic FastAPI backend for MVP.
- Real-time WebSocket collaboration — polling-based dashboard updates are sufficient for MVP.

---

## 3. Target Users

- **On-call engineers** — view active incidents, severity, status, and agent progress.
- **Incident commanders** — approve recovery actions, review RCA and resolution recommendations.
- **Platform/SRE engineers** — inspect service dependency graph, historical incidents, lessons learned.
- **Judges / evaluators** — inspect the persisted Relate graph to verify connected graph memory.

---

## 4. Core Features

| Feature | Description |
|---|---|
| Incident ingestion & detection | Accept simulated alerts/events; create incident records. |
| Triage Agent | Classify incident, set severity/priority, identify affected services. |
| Investigation Agent | Gather logs/metrics/alerts/deployments; build evidence timeline. |
| Root Cause Analysis Agent | Correlate evidence + graph relationships; identify likely root cause with confidence. |
| Resolution Agent | Retrieve prior resolutions; recommend corrective actions; prepare recovery plan. |
| Human Approval Gate | Require explicit approval before sensitive recovery actions. |
| Communication Agent | Generate summaries, status updates, technical reports. |
| Relate Graph Memory | Persistent, connected graph of incidents, services, deployments, evidence, root causes, resolutions, lessons. |
| SQLite Application DB | Structured incident records, audit logs, approval state, auth (separate from graph). |
| OpenRouter AI access | LLM calls via OpenRouter using a free model. |
| Frontend dashboard | Enterprise incident response UI (see Section 7). |
| Knowledge accumulation | Lessons learned and resolutions stored in Relate across incidents. |

---

## 5. Five Specialized Agents

1. **Triage Agent** — classifies incoming incidents, determines severity and priority, identifies potentially affected services.
2. **Investigation Agent** — examines logs, metrics, alerts, deployments, and service dependencies; collects evidence; builds investigation timeline.
3. **Root Cause Analysis (RCA) Agent** — correlates evidence and graph relationships; identifies likely root causes; explains conclusions with supporting evidence and confidence.
4. **Resolution Agent** — retrieves relevant previous resolutions; recommends corrective actions; prepares recovery plans; requires human approval before sensitive actions.
5. **Communication Agent** — generates incident summaries; produces status updates and technical reports; communicates incident progress.

Agents share context, coordinate tasks, preserve findings in the graph, and handle failures.

---

## 6. Incident Lifecycle (MVP)

```
Incident Source
  → Incident Detection
  → Incident Creation (SQLite + Relate node)
  → Triage (classify, severity, affected services)
  → Investigation (collect evidence, timeline)
  → Graph Context Retrieval (Relate: similar incidents, dependencies)
  → Root Cause Analysis (correlate evidence + graph)
  → Resolution Recommendation (retrieve prior resolutions)
  → Human Approval (gate for sensitive actions)
  → Recovery Simulation (simulated recovery execution)
  → Communication (summary, status update)
  → Incident Report (final technical report)
  → Knowledge & Lessons Stored in Relate (lesson LEARNED_FROM incident)
```

Each stage writes findings back to Relate graph memory so subsequent agents and future incidents can reuse them.

---

## 7. Dashboard Requirements (Enterprise-Grade)

- Incident overview (active vs. resolved counts, severity distribution)
- Active and resolved incident lists
- Severity and status indicators (badges, color-coded)
- Service dependency visualization (graph view)
- Agent activity and execution status (per-agent state)
- Investigation timeline (chronological evidence/events)
- Root cause analysis with evidence and confidence
- Resolution recommendations
- Human approval interface (approve/reject recovery actions)
- Historical incident search
- Graph knowledge visualization (Relate graph inspection)
- Incident reports (PDF/viewable technical reports)

The interface must feel like a real enterprise incident management product — not a generic AI chatbot template. Frontend design work will use **Impeccable** when implementation begins.

---

## 8. Hackathon MVP Scenario

Simulated e-commerce environment:

- **Payment Service** experiences a database-related failure.
- **Orders Service** depends on Payment Service.
- A recent **deployment** is available as evidence.
- System detects and creates an incident.
- Five agents investigate and collaborate.
- Relate connects incident, services, deployment, evidence, previous incidents, and resolutions.
- RCA agent identifies a likely root cause.
- Resolution agent recommends a recovery.
- Human approves the simulated recovery.
- System generates a final incident report and stores lessons in Relate.

The demonstration must **visibly prove** that Relate is being used as persistent, connected graph memory (judges can inspect stored nodes and edges).

---

## 9. Reliability, Security & Concurrency Requirements

- Agent failures and retries (bounded retry with backoff).
- Duplicate incident detection (hash/ fingerprint on source + signature).
- Persistent incident history (SQLite + Relate).
- Task ownership and coordination (orchestrator assigns owners; no two agents own the same task).
- Concurrent agent execution (asyncio; isolated agent contexts).
- Explicit safeguards against conflicting actions (approval gate + idempotency keys).
- Human approval for sensitive recovery operations.
- API authentication and authorization (API keys / bearer tokens).
- Audit logs (who/what/when for every state change and approval).
- Safe handling of secrets (env vars; never logged; no secrets in repo).
- Model timeouts and rate limits (retry with jitter; circuit breaker).
- Graph storage does **not** automatically solve concurrency or task coordination — coordination lives in the orchestration layer + SQLite.

---

## 10. Technical Constraints & Implementation Status

| Component | Technology | Status |
|---|---|---|
| Backend API | Python + FastAPI | ✅ M2/M3 Complete |
| Session Management | FastAPI + SQLAlchemy (M3) | ✅ M3 Complete |
| AI model access | OpenRouter (free model) | ⬜ M7 Planned |
| Application DB | SQLite | ✅ M2/M3 Complete |
| Frontend | React + TypeScript + Vite | ⬜ M6 Planned |
| Testing | Pytest + frontend tools | ✅ M1/M2/M3 Complete |
| Version control | Git + GitHub | ✅ Complete |

**Relate SDK:** `relate-db` v1.5.0 verified against official documentation at https://relatedb.ai/docs. API: `relate.connect(path)`, `db.execute(cypher, parameters)`.


---

## 11. Success Criteria (MVP)

1. A simulated Payment Service database failure is detected and an incident is created.
2. All five agents execute in sequence and collaborate via shared graph context.
3. Relate contains connected nodes/edges: incident, services, deployment, evidence, root cause, resolution, lesson.
4. RCA identifies a plausible root cause with evidence and confidence.
5. Resolution agent recommends a recovery; human approves it via the dashboard.
6. Communication agent generates a final incident report.
7. Lessons learned are stored in Relate and retrievable for future incidents.
8. Dashboard displays all required views and the graph is inspectable.
9. Graph persists across a backend restart.

---

## 12. Out of Scope for MVP

- Real monitoring integrations, webhook ingestion from external systems.
- Real infrastructure remediation (k8s rollbacks, service restarts) — simulated only.
- Multi-user auth beyond API keys; SSO; fine-grained RBAC.
- WebSockets / real-time collaboration.
- Mobile app.
- Graph sharding/clustering; Relate production deployment ops.
