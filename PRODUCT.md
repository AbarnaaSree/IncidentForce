# Product

<!-- impeccable:product-schema 1 -->

## Platform
web

## Users
On-call engineers who view active incidents, severity, status, and agent progress during an incident. Secondary: incident commanders (approve recovery actions, review RCA), platform/SRE engineers (inspect service graph, historical incidents, lessons), judges/evaluators (inspect persisted Relate graph).

## Product Purpose
Graph-powered autonomous AI incident response dashboard. Detects, triages, investigates, analyzes, and recommends resolution for IT incidents via five specialized agents collaborating through shared Relate graph memory. Success = on-call engineer can understand an incident's state, agent progress, and approve recovery from a single dashboard.

## Positioning
Multiple AI agents collaborate through shared, persistent graph memory (Relate) — not independent chatbots. Explicit human approval before sensitive recovery actions. Complete end-to-end incident workflow in a simulated e-commerce environment.

## Operating Context
Simulated e-commerce environment (Payment Service DB failure, Orders Service dependency, recent deployment as evidence). Polling-based updates (no WebSockets). Single FastAPI backend + SQLite + Relate graph. Frontend consumes existing REST APIs only — no new backend contracts for M6. Frontend-only scope: M6 does not modify backend APIs, database models, session lifecycle logic, incident management, or graph synchronization.

## Capabilities and Constraints
- Consumes M1-M5 FastAPI endpoints: incidents, sessions, websites, capabilities, health
- React + TypeScript + Vite frontend
- Polling-based refresh (no WebSockets)
- Must preserve all M1-M5 backend functionality and API contracts unchanged
- Full dashboard scope: incidents, agent sessions, website monitoring, graph visualization, human approval UI, reports
- Graph page: only existing supported backend REST APIs; never connects directly to Relate from frontend; honest unavailable state if graph export is unavailable
- Approvals page: displays actual approval-related incident states only; no fake approve/reject actions; changing incident status is not treated as approval unless backend explicitly supports and records it
- Reports: reuses existing session reports, incident details, and incident events; no fabricated report data; clearly identifies frontend-assembled summaries vs backend-generated reports
- Agent types discovered dynamically from backend `/api/v1/capabilities/agents`; not hardcoded

## Brand Commitments
IncidentForce — graph-powered autonomous AI incident response platform. Enterprise-grade, not a generic AI chatbot template.

## Evidence on Hand
- PROJECT_SPEC.md, ARCHITECTURE.md, AGENT_DESIGN.md, DEVELOPMENT_ROADMAP.md, README.md
- Backend API implementations (incidents.py, sessions.py, websites.py, capabilities.py, main.py, schemas.py, models.py, registry.py)
- No existing frontend code (greenfield M6)
- Backend seed services: database (platform-data, high), payment (payments, high), orders (orders, high)
- No PRODUCT.md or DESIGN.md existed prior to this file

## Product Principles
1. Operate mode first: scanability, consistency, native expectations
2. Preserve all M1-M5 API contracts; frontend adapts to backend, not vice versa
3. Real data ranges from seed services (database, payment, orders)
4. Graph memory visibility is a differentiator — make Relate inspectable via backend APIs only
5. Human approval gate is a first-class UI citizen; no fabricated approval actions
6. Agent types discovered dynamically, not hardcoded
7. Frontend-assembled data is clearly labeled vs backend-generated

## Accessibility & Inclusion
Omit when no product-specific requirement was established.
