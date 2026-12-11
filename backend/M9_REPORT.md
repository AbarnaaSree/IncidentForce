# IncidentForce M9 Report — Collaboration and Governance

## Status

M9 implementation is present, with a local MCP regression check still blocked by the installed Python environment (details below). No commit or push was made.

## Architecture assessment

The existing application is FastAPI with SQLAlchemy 2.x and SQLite as its operational store. Existing M1–M8 routers are registered in `backend/app/main.py`; services own ingestion, lifecycle, monitoring, graph outbox, and OpenRouter behavior. M8 CLI/MCP call the API over HTTP. Before M9 there was no authentication, team membership, authorization, or migration history; database setup used `Base.metadata.create_all()`.

M9 retains SQLite as the source of truth and the existing dedicated graph-writer/outbox. It adds authenticated API boundaries and ORM-level workspace scoping for incidents, their events/alerts, agent sessions and logs, websites and checks. Capability definitions remain global reference metadata. Health remains public. Relate is not queried or written from M9 routes.

## Implementation summary

- Argon2 was not available in the local environment; password hashing uses the established `bcrypt` library at cost 12.
- Signed HS256 bearer access tokens use `PyJWT`, expire after a configurable period, and are invalidated on logout with a SQLite token revocation record.
- Open account creation is allowed only for the first owner. Subsequent users join via a hashed, seven-day invitation token. Invitations are delivered manually; there is no email integration.
- The current user selects an authorized team through `X-IncidentForce-Team`; if omitted, the first membership is selected. The React client keeps its bearer token in `sessionStorage` for the active browser tab, while the M8 HTTP client reads `INCIDENTFORCE_API_TOKEN` from its process environment.
- Role permissions are centralized in `backend/app/services/authorization.py`.
- Audit writes and in-app notifications are stored in the operational SQLite database. Audit records have no update/delete API.
- Approval decisions use a conditional database update to prevent duplicate decisions. A decision records review only; it never executes the requested action.

## Database changes and migration

New tables: `users`, `teams`, `team_memberships`, `team_invitations`, `revoked_tokens`, `approval_requests`, `notifications`, and `audit_events`.

Nullable indexed `team_id` foreign keys were added to `incidents`, `agent_sessions`, and `websites`. The initial Alembic revision detects pre-Alembic databases, adds the tables and uses SQLite batch table alteration to add ownership columns without discarding operational rows. On first-owner bootstrap, legacy rows with no team are assigned to that owner’s workspace. The application applies `alembic upgrade head` during startup before `create_all()`; operators can also run `python -m alembic -c backend/alembic.ini upgrade head` from the repository root.

The migration test constructed a pre-M9 schema with a persisted incident, ran the migration, and verified the row remained and gained a nullable `team_id`.

## Authentication and roles

Set `INCIDENTFORCE_SECRET_KEY` to a private random value of at least 32 characters. The process starts if it is missing, but authentication endpoints return HTTP 503. `INCIDENTFORCE_ACCESS_TOKEN_MINUTES` defaults to 480 and must be 5–1440. Passwords require at least 12 characters and are never stored in plaintext. Login responses do not distinguish unknown accounts from incorrect passwords. Tokens are never returned by the user-profile route or written to audit metadata.

| Role | Permissions |
|---|---|
| Owner | Team administration, membership management, operational writes, approval requests/review, reports and audit reads |
| Admin | Membership management, operational writes, approval requests/review, reports and audit reads |
| Operator | Operational writes, approval requests, reports |
| Viewer | Read-only operational access and reports |

`GET /health` and capability registry metadata remain public/global. All other existing operational and AI APIs require an authenticated account. Incident/session/website writes require `resources.write`; team-specific APIs validate membership and central role permissions. ORM read criteria and write assignment scope operational records to the selected team. Cross-team resource IDs return as not found.

## Approval lifecycle

Routes:

- `POST /api/v1/teams/{team_id}/approvals`
- `GET /api/v1/teams/{team_id}/approvals`
- `POST /api/v1/teams/{team_id}/approvals/{approval_id}/decision`

Requests are limited to incident, session, website, or service targets that exist; team-owned targets must belong to the selected workspace. Requests expire after seven days and are marked expired when the inbox is read. Owner/Admin roles decide, requesters cannot review their own requests, and conditional updates prevent repeated decisions. Approved requests remain advisory records only; no recovery or session action is executed by approval.

## Reports, notifications, audit

- `GET /api/v1/teams/{team_id}/reports/operations` aggregates incident status/severity, session status/agent type, website/check availability, and approval status from SQLite. It supports `start`, `end`, and `export=json|csv`.
- `GET /api/v1/notifications`, `POST /api/v1/notifications/{id}/read`, and `POST /api/v1/notifications/read-all` provide per-user in-app notifications.
- `GET /api/v1/teams/{team_id}/audit` is restricted to Owner/Admin and paginated.
- Audit events are created for bootstrap/login/logout, team/member/role/ownership operations, incident creation/status changes, session creation/lifecycle changes, website configuration/check requests, approvals, report generation, and website availability transitions.
- Notifications are created for incidents, terminal session outcomes, website offline/reconnected transitions, team membership changes, and approval events.

No email, SMS, push, WebSocket, or external notification delivery is implemented.

## API endpoints

- Authentication: `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `POST /api/v1/auth/accept-invitation`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout`.
- Teams: `GET|POST /api/v1/teams`, `GET|PATCH /api/v1/teams/{team_id}`, `GET /api/v1/teams/{team_id}/members`, `POST /api/v1/teams/{team_id}/members`, `PATCH|DELETE /api/v1/teams/{team_id}/members/{member_id}`, `POST /api/v1/teams/{team_id}/invitations`, `POST /api/v1/teams/{team_id}/transfer-ownership/{member_id}`.
- Governance: approval, operations report, notifications, and audit routes listed above.
- Existing M1–M8 endpoints remain registered. CLI/MCP remain HTTP clients; set `INCIDENTFORCE_API_TOKEN` and `INCIDENTFORCE_TEAM_ID` for protected resources. No administrative or mutation tool was added to MCP.

## Frontend integration

Added a login/initial-owner/invitation acceptance screen, bearer and team headers in the centralized API client, team selector, team/member management page, in-app notification popover, review/request UI for approvals, and team report/audit summaries. Existing pages and styling remain otherwise intact. Frontend verification below is build-only; no browser session was used.

## Tests and verification

- M9 tests now cover authentication/role/team flow, notification access after membership removal, cross-team ingestion collisions, notification/audit behavior, fresh and legacy migrations, repeated upgrades, and M8 client auth configuration.
- The shell's global Python 3.11 user site has Pydantic 2.9.2 and cannot collect the MCP tests. The repository already has an aligned `.venv`; use it (or activate it) for project commands.
- Full backend suite under `.venv` (Python 3.11.0, Pydantic 2.14.4, MCP 2.3.0): **317 passed**. `pip check` reports no broken requirements in this environment.
- `npx tsc -b` and `npm run build`: passed in final frontend verification.
- Alembic upgrade test: passed as part of the M9 tests.
- MCP server protocol/stdio behavior was not independently reverified during M9.

## Known limitations and security boundaries

- No MFA, federation, password reset flow, rate limiting, or refresh tokens. Access-token revocation is persisted in SQLite; stale revocation rows are not yet pruned. Browser bearer tokens remain readable to same-origin JavaScript for the active tab; an HttpOnly cookie design is preferable for public deployments.
- The first-owner bootstrap is open only while no user exists. Invitations are manual and token-based because email delivery is not implemented.
- The existing API has no authentication for monitoring-system service identities; M9 protects the incident ingestion HTTP route, so integrations must provide a normal team bearer token. A dedicated service-account/token model is future work.
- Service catalog records and capability metadata remain global because current models do not contain team ownership.
- Session lifecycle operations are available to Operator/Admin/Owner; approval records are not coupled to session transitions or recovery execution.
- Legacy resources are assigned to the first owner’s workspace on first registration. Existing service `owner_team` labels are not translated into team memberships.
- Team activity reporting is represented by the separate audit endpoint; notification delivery is in-app only.
- The earlier M9 test environment did not meet the MCP SDK's Pydantic minimum. M10 reran the full suite in the repository `.venv`; see the validation addendum below.

## M9 security remediation addendum

M10 follow-up supersedes the earlier environment blocker: the complete backend suite passes in the existing project `.venv` (Python 3.11.0, Pydantic 2.14.4, MCP 2.3.0). See `backend/M10_REPORT.md` for the exact final run and deployment review.

- Notification list, single-read, and read-all queries enforce current membership at query time. Personal notifications remain available to their recipient. Missing and inaccessible notification IDs both return the same 404 response.
- Incident fingerprint uniqueness is team-scoped. New idempotency keys are stored in `team_idempotency_keys`, so identical fingerprints and keys can safely be used by separate teams. Legacy global idempotency rows are replayed only when the incident belongs to the requesting team.
- `m9_tenant_dedupe` is explicit and preserves operational rows. Its downgrade is intentionally unsupported because restoring global uniqueness would require reconciling cross-team collisions; restore a database backup to roll back. Fresh database creation, legacy database upgrade, and repeated upgrade at head are covered.
- Repeating a role update to the current role returns success without writing another audit event or notification. Notification insertion uses SQLite conflict-safe deduplication.
- Unknown-account login attempts verify against a process-generated dummy bcrypt hash. No application-level login throttle is included; deployments must rate-limit login requests at the reverse proxy, API gateway, or equivalent edge, with limits shared across workers. No timing-based authentication tests are used.
- Regression coverage includes removed-team notifications, cross-team fingerprint and idempotency collisions, repeated role updates, and migration safety.

## Remediation validation

- Project environment: `D:\IncidentForce\.venv\Scripts\python.exe` (Python 3.11.0), Pydantic 2.14.4, MCP 2.3.0, pytest 8.3.3. No new environment or package changes were required.
- CLI `incidentforce --help`, MCP server import, and `python -m pip check`: passed under `.venv`.
- Full `python -m pytest backend/tests -v`: **317 passed**. A compact confirmation run completed in 37.31 seconds with the same 317 passing tests.
- The 11 test warnings are two Starlette deprecations, four SQLAlchemy identity-conflict warnings in constraint tests, and five Alembic `path_separator` deprecation warnings.
- `npx tsc -b`: passed. `npm run build`: passed (TypeScript compilation and Vite production build).
- `git diff --check`: passed.

Readiness recommendation: **M9 security remediation and project dependency verification are ready**. Use the repository `.venv` for development and CI; the bare global `python` and standalone `pytest` commands resolve to unrelated installations. Production release still requires deployment-level login rate limiting as documented above.

## Final milestone status

M9 backend and minimum frontend implementation are in place, migration upgrade and scoped collaboration tests pass, and no commit was created. Full backend verification passes when run with the existing project virtual environment. Production deployment must provide login rate limiting at the edge.
