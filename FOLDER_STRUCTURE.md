# IncidentForce — Proposed Folder Structure

```
incidentforce/
├── PROJECT_SPEC.md
├── ARCHITECTURE.md
├── GRAPH_SCHEMA.md
├── AGENT_DESIGN.md
├── DEVELOPMENT_ROADMAP.md
├── TECHNICAL_DECISIONS.md
├── DEMO.md
├── README.md
├── .gitignore
├── requirements.txt          # Pinned Python deps (not installed yet)
├── requirements-dev.txt      # Lint/test deps
├── pyproject.toml            # Python project config (optional)
├── .env.example              # Template for secrets (OPENROUTER_API_KEY, RELATE_*)
├── docker-compose.yml        # Optional local dev services
│
├── backend/                  # Python + FastAPI application
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py           # FastAPI app, health, middleware
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── deps.py       # Auth, DB session dependencies
│   │   │   ├── incidents.py  # Incident CRUD endpoints
│   │   │   ├── ingestion.py  # Incident detection/ingestion
│   │   │   ├── orchestrator.py
│   │   │   ├── agents.py     # Agent execution endpoints
│   │   │   ├── approvals.py  # Human approve/reject
│   │   │   ├── reports.py    # Incident reports
│   │   │   └── graph.py      # Graph inspection/export
│   │   ├── core/
│   │   │   ├── config.py     # Pydantic settings (env vars)
│   │   │   └── security.py   # Auth, audit logging
│   │   ├── database.py       # SQLite connection/session
│   │   ├── models.py         # SQL models (incidents, audit, approvals, etc.)
│   │   ├── schemas.py        # Pydantic request/response schemas
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── ingestion.py
│   │   │   ├── audit.py
│   │   │   ├── evidence.py   # Simulated log/metric fetch
│   │   │   ├── approval.py
│   │   │   └── report.py
│   │   ├── graph/
│   │   │   ├── __init__.py
│   │   │   ├── client.py     # Relate connection (relate-db SDK; single connection, thread-bound)
│   │   │   ├── schema.py     # Node/edge type definitions, Cypher templates
│   │   │   └── repository.py # Graph write/read operations (RelateRepository; serializes writes, retries conflicts)
│   │   ├── orchestrator/
│   │   │   ├── __init__.py
│   │   │   ├── state_machine.py
│   │   │   └── orchestrator.py
│   │   ├── agents/
│   │   │   ├── __init__.py
│   │   │   ├── base.py       # Common Agent interface
│   │   │   ├── llm.py        # OpenRouter client wrapper
│   │   │   ├── triage.py
│   │   │   ├── investigation.py
│   │   │   ├── rca.py
│   │   │   ├── resolution.py
│   │   │   └── communication.py
│   │   └── middleware/
│   │       └── audit.py
│   ├── tests/
│   │   ├── __init__.py
│   │   ├── conftest.py
│   │   ├── test_ingestion.py
│   │   ├── test_graph.py
│   │   ├── test_triage.py
│   │   ├── test_investigation.py
│   │   ├── test_rca.py
│   │   ├── test_resolution.py
│   │   ├── test_approval.py
│   │   ├── test_communication.py
│   │   ├── test_e2e_mvp.py
│   │   └── test_orchestrator.py
│   └── scripts/
│       ├── relate_persistence_test.py
│       ├── simulate_ecommerce.py
│       ├── run_mvp_demo.py
│       └── export_graph.py
│
├── frontend/                 # React + TypeScript + Vite
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── eslint.config.js
│   ├── public/
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── index.css
│       ├── api/              # API client (axios/fetch)
│       ├── components/
│       │   ├── common/       # Buttons, badges, tables, modals
│       │   ├── dashboard/    # Incident overview widgets
│       │   ├── incident/     # Incident list/detail
│       │   ├── timeline/     # Investigation timeline
│       │   ├── rca/          # Root cause view
│       │   ├── approval/     # Human approval interface
│       │   ├── graph/        # Graph knowledge visualization
│       │   └── reports/      # Incident report view
│       ├── pages/
│       │   ├── Dashboard.tsx
│       │   ├── IncidentList.tsx
│       │   ├── IncidentDetail.tsx
│       │   ├── ApprovalPage.tsx
│       │   ├── GraphView.tsx
│       │   └── ReportsPage.tsx
│       ├── store/            # State management (optional)
│       ├── types/            # TypeScript types
│       ├── utils/
│       └── assets/
│       └── tests/            # Vitest / React Testing Library
│
├── docs/                     # Additional docs (diagrams, design tokens)
│   └── design/
│       └── DESIGN.md         # Impeccable-informed design tokens (later)
│
├── tests/
│   └── e2e/                  # Playwright E2E (optional)
│
└── .github/
    └── workflows/
        └── ci.yml            # Pytest + frontend build + lint
```

## Naming Conventions

- Python modules: `snake_case`
- Python classes: `PascalCase`
- FastAPI routes: kebab-case paths (`/incidents/{id}/approve`)
- React components: `PascalCase.tsx`
- React hooks: `camelCase`
- Git branches: `m<N>-<short-name>` (e.g., `m3-relate-graph-memory`)
- Git tags: `m<N>-<short-name>` (e.g., `m3-relate-graph-memory`)

## Where Each Deliverable Lives

| Deliverable | Location |
|---|---|
| PROJECT_SPEC.md | Root |
| ARCHITECTURE.md (incl. Mermaid diagrams) | Root |
| GRAPH_SCHEMA.md (Relate entities/relationships) | Root |
| AGENT_DESIGN.md | Root |
| DEVELOPMENT_ROADMAP.md | Root |
| TECHNICAL_DECISIONS.md (risks & mitigations) | Root |
| Proposed folder structure | Root (`FOLDER_STRUCTURE.md`) |
| Mermaid system architecture diagram | `ARCHITECTURE.md` §3 |
| Mermaid incident lifecycle sequence diagram | `ARCHITECTURE.md` §5 |
| Graph schema diagram (Mermaid) | `GRAPH_SCHEMA.md` §3 |

## Risks & Mitigations

Full risk register with likelihood/impact/mitigation is in `TECHNICAL_DECISIONS.md` §7. Top risks:

1. **Relate single-writer-per-process** — mitigated by single FastAPI process as sole writer; all agent writes serialized through `RelateRepository`; judges read via `/graph/export` or `relate --read-only`.
2. **Relate write-write conflicts not auto-retried** — orchestrator retries retryable conflicts with backoff.
3. **Relate Python connection thread-bound** — `RelateRepository` pins connection to event-loop thread; asyncio lock for serialization.
4. **OpenRouter free model rate limits** — retry with jitter + backoff; response caching.
5. **LLM nondeterminism** — require evidence citations + confidence; demo based on explainability.
6. **Graph visualization complexity** — lightweight library / simple SVG; small scope.
