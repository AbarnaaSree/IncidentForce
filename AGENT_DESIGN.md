# IncidentForce — Agent Design

**Version:** 1.0 (MVP)
**Status:** Draft — pre-implementation

---

## 1. Agent Collaboration Model

All five agents share context through **Relate graph memory** and coordinate through the **Agent Orchestrator** (FastAPI backend). The orchestrator owns the incident lifecycle state machine and assigns exactly one owner per task.

Agents are **not** independent. Each agent:
1. Reads relevant context from Relate + SQLite before acting.
2. Invokes the LLM via OpenRouter.
3. Writes findings back to Relate (nodes/edges) and operational state to SQLite.
4. Reports execution status (`pending` → `running` → `completed`/`failed`) to the orchestrator.
5. Handles its own failures with bounded retries; unrecoverable failures escalate to the orchestrator.

Shared context includes: incident details, service graph, deployment history, collected evidence, prior similar incidents, prior resolutions, and lessons learned.

---

## 2. Common Agent Interface (Proposed)

Every agent implements a consistent async interface:

```
AgentInput:
  incident_id: str
  context: dict  # pulled from Relate + SQLite
  llm_client: OpenRouterClient
  graph_client: RelateClient  # relate-db SDK (verified); wraps relate.connect + db.execute
  db: SQLiteConnection

AgentOutput:
  status: "completed" | "failed"
  findings: dict
  graph_writes: list[{nodes, edges}]
  confidence: float | None
  error: str | None
```

Agents must be idempotent: re-running an agent on the same incident must not duplicate graph nodes/edges (use upsert keyed by deterministic identifiers).

---

## 3. Triage Agent

**Role:** Classifies incoming incidents, determines severity and priority, identifies potentially affected services.

### Inputs
- Incident record (title, description, source, fingerprint, detected_at).
- Related alerts (`TRIGGERED_BY` edges in Relate).
- Affected candidate services (from detection payload or service graph).
- Historical similar incidents (`SIMILAR_TO` edges) for severity calibration.

### LLM Prompt Focus
- Classify incident category (e.g., database, network, deployment, dependency, security).
- Assign severity (P1–P4 / critical–low) and priority.
- Identify affected services with justification.

### Outputs
- `category`, `severity`, `priority`, `affected_services: [service_id]`, `reasoning`.

### Graph Writes
- Incident node updated with `severity`, `priority`, `category`.
- `AFFECTS` edges: Incident → each affected Service.
- Triage finding node (optional) linked to Incident.

### Failure Handling
- If LLM fails to classify: default severity = P3, priority = medium, affected services = empty; log and continue to investigation.

---

## 4. Investigation Agent

**Role:** Examines logs, metrics, alerts, deployments, and service dependencies; collects evidence; builds an investigation timeline.

### Inputs
- Incident + affected services (from Triage).
- Service dependency graph (`DEPENDS_ON` edges) to determine blast radius.
- Recent deployments (`CHANGED` edges) affecting involved services.
- Simulated logs, metrics, alerts (from the e-commerce simulator).

### LLM Prompt Focus
- Identify relevant evidence sources.
- Extract key events and timestamps.
- Build a chronological investigation timeline.
- Flag anomalies (e.g., deployment immediately before error spike).

### Outputs
- `evidence_items: [{type, source, content, timestamp, confidence}]`
- `timeline: [{timestamp, event, source}]`
- `anomalies: [description]`
- `blast_radius_services: [service_id]`

### Graph Writes
- `Evidence` nodes for each evidence item.
- `HAS_EVIDENCE` edges: Incident → Evidence.
- `COLLECTED_BY` edges: Evidence → Investigation Agent.
- `Evidence → Service` edges (which service the evidence relates to).
- Investigation timeline node linked to Incident.

### Failure Handling
- If evidence collection partially fails: proceed with available evidence; mark missing sources; continue to RCA.
- If all evidence sources unavailable: set investigation status = `insufficient_evidence`; RCA proceeds with graph-only context.

---

## 5. Root Cause Analysis (RCA) Agent

**Role:** Correlates evidence and graph relationships; identifies likely root causes; explains conclusions with supporting evidence and confidence.

### Inputs
- Incident + collected evidence (`HAS_EVIDENCE`).
- Service dependency graph (`DEPENDS_ON`) for blast radius.
- Recent deployments (`CHANGED`) as candidate change evidence.
- Prior similar incidents and their root causes (`SIMILAR_TO` → `HAS_ROOT_CAUSE`).

### LLM Prompt Focus
- Correlate evidence with graph relationships (e.g., deployment → service change → error spike).
- Propose likely root cause(s).
- Assign confidence (0.0–1.0) and likelihood.
- Cite supporting evidence IDs for each root cause.
- Explain reasoning trace.

### Outputs
- `root_causes: [{title, description, likelihood, confidence, supporting_evidence_ids, reasoning}]`
- `primary_root_cause_id`

### Graph Writes
- `RootCause` nodes for each proposed cause.
- `HAS_ROOT_CAUSE` edges: Incident → Root Cause.
- `SUPPORTS` edges: Evidence → Root Cause.
- `INDICATES` edges: Alert → Root Cause (where applicable).
- `IDENTIFIED_BY` edges: Root Cause → RCA Agent.

### Failure Handling
- If confidence below threshold (e.g., <0.4): mark root cause = `unresolved`; still write candidate causes; continue to Resolution (which can recommend generic remediation).
- If LLM returns no root cause: write `RootCause: Undetermined` with confidence 0.0.

---

## 6. Resolution Agent

**Role:** Retrieves relevant previous resolutions; recommends corrective actions; prepares recovery plans; requires human approval before sensitive actions.

### Inputs
- Incident + primary root cause (from RCA).
- Prior resolutions from similar incidents (`SIMILAR_TO` → `RESOLVES` → Resolution nodes).
- Service criticality and affected services.
- Human approval state (from SQLite).

### LLM Prompt Focus
- Match current root cause to historical resolution patterns.
- Recommend corrective action(s) with steps.
- Classify action sensitivity (sensitive = requires human approval; non-sensitive = auto-executable in simulation).
- Prepare a recovery plan with rollback considerations.

### Outputs
- `recommended_actions: [{action, description, sensitivity, steps, rollback}]`
- `recovery_plan: {summary, steps, estimated_time, rollback_plan}`
- `resolution_id`

### Graph Writes
- `Resolution` node with `status=proposed`.
- `RECOMMENDED_BY` edges: Resolution → Resolution Agent.
- `RESOLVES` edge: Resolution → Incident (status pending approval).
- Link to prior `Resolution` nodes used as precedent.

### Human Approval Gate
- Sensitive actions (e.g., restart database, scale infrastructure) require `status=approved` in SQLite before execution.
- Orchestrator blocks execution until approval recorded.
- Approval/rejection stored with approver, timestamp, rationale (audit log).

### Failure Handling
- If no prior resolution found: recommend generic remediation (e.g., "investigate manually") with low confidence.
- If human rejects: write `Resolution.status=rejected`; incident remains open; Communication agent notified.

---

## 7. Communication Agent

**Role:** Generates incident summaries; produces status updates and technical reports; communicates incident progress.

### Inputs
- Full incident subgraph from Relate (incident, services, evidence, root cause, resolution, lesson).
- Agent execution statuses and timeline from SQLite.
- Human approval decision.
- Recovery result (simulated).

### LLM Prompt Focus
- Compose executive summary (business impact).
- Compose technical incident report (timeline, root cause, evidence, resolution, lessons).
- Generate status updates for stakeholders.
- Tone: professional, enterprise-grade, non-alarmist.

### Outputs
- `incident_summary: str`
- `technical_report: str`
- `status_update: str`
- `lessons_learned: str`

### Graph Writes
- `Lesson` node with `LEARNED_FROM` edge to Incident.
- `APPLIES_TO` edges: Lesson → affected Services.
- Report text stored in SQLite (incident report record); summary written to Relate as a report node (optional).

### Failure Handling
- If report generation fails: use template-based fallback report from structured agent outputs; still mark incident as resolved/closed.

---

## 8. Agent Execution Order & Handoffs

```
Triage → Investigation → RCA → Resolution → [Human Approval] → Recovery (simulated) → Communication
```

Handoff contract: each agent's `AgentOutput` becomes part of the `context` for the next agent. The orchestrator merges Relate graph writes and SQLite state between agents.

---

## 9. Failure & Retry Policy

| Failure Type | Response |
|---|---|
| LLM timeout / rate limit | Retry with exponential backoff (max 3 attempts); then circuit-break and use degraded output. |
| LLM malformed output | Parse with fallback; if unparseable, use default/safe values and continue. |
| Relate write failure | Retry write; if persistent, mark agent `failed` and alert; incident state preserved in SQLite. |
| Duplicate incident detected | Skip agent execution; return existing incident; log duplicate. |
| Human rejection of recovery | Mark resolution rejected; do not execute; Communication agent generates update. |

---

## 10. Concurrency & Safety

- One owner per task (orchestrator-enforced in SQLite).
- Agents run as isolated asyncio tasks; graph writes serialized through orchestrator.
- Idempotency keys prevent duplicate graph nodes/edges on re-run.
- No agent executes sensitive actions without human approval recorded in SQLite.

---

## 11. Open Questions (to resolve before implementation)

1. Exact LLM invocation pattern per agent (system prompt, temperature, max tokens, model selection).
2. Whether each agent uses the same OpenRouter free model or role-specific models.
3. Confidence thresholds for RCA progression to Resolution.
4. Definition of "sensitive action" requiring human approval (configurable list).
5. Relate index/constraint Cypher syntax for `Incident(fingerprint)` uniqueness (to test in M1 spike).
