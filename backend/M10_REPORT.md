# IncidentForce M10 — Final Testing, Security and Deployment

Date: 2026-12-11  
Branch: `main`  
Base commit: `f655aa0` (`feat(m9): add team collaboration and governance`)

## Recommendation

**READY WITH LIMITATIONS.** The complete backend suite passes, the frontend typecheck and production build pass, and an in-process application smoke test verified health, Relate readiness, initial-owner registration, authenticated incident listing, and CORS preflight. A separate Uvicorn process exited during startup after Alembic logs and did not begin accepting HTTP requests; the captured logs contained no exception. Repeat process-level HTTP verification in the target deployment environment before treating the service as deployment-ready. Configure edge login rate limiting before public exposure.

## Work completed

- Reviewed README, the existing milestone reports (M1–M3 and M5–M9; no M4 report is present), backend routers/services/models, Alembic revisions, graph writer/outbox, website monitor, AI service, CLI/MCP tools, and frontend routes/API client.
- Made CORS configurable through `INCIDENTFORCE_CORS_ORIGINS` as comma-separated explicit origins. Development localhost origins remain the default; wildcard `*` is rejected.
- Fixed the documented Relate store setting. The manager now honors `INCIDENTFORCE_RELATE_STORE`, then the documented legacy `RELATE_STORE_PATH`, then the existing default. The unsupported `RELATE_DURABILITY_MODE` example was removed; the SDK uses its default full durability behavior.
- Added five configuration regressions for CORS defaults, explicit origins, wildcard rejection, Relate path aliases, and the default Relate path.
- Updated `.env.example`, README setup/deployment instructions, and the historical M9 report’s environment note.
- Preserved the FastAPI, SQLite/Alembic, embedded Relate, serialized writer/outbox, React/Vite, CLI, and read-only/advisory MCP architecture. No recovery execution or new autonomous action was introduced.

## Security review

- **Secrets:** `.env` is ignored by Git and was absent during inspection. `.env.example` contains placeholders only. Signing and OpenRouter secrets remain backend-only; do not use secret values in `VITE_*` variables.
- **Authentication:** HS256 JWT signing requires a 32-character minimum secret; access tokens expire and logout revocation is persisted in SQLite. Passwords use bcrypt cost 12; unknown accounts use dummy bcrypt verification. Login throttling is not implemented.
- **Authorization and IDOR:** team membership and role checks are centralized; ORM scoping covers team-owned resources and child records. M9 notification listing/read/read-all membership predicates and the removed-team regression remain intact. Approval resource ownership is checked before request creation.
- **Approvals and MCP:** approval records only store human decisions and never execute requested actions. MCP remains read-only and advisory, calls the HTTP API, and has no shell, filesystem, SQL, lifecycle mutation, website mutation, or recovery tool.
- **CORS:** explicit environment-configured origins; credentials are disabled. Configure exact trusted frontend origins or use same-origin reverse proxying.
- **Input/SQL:** FastAPI/Pydantic bounds and enums validate inputs. Operational queries use SQLAlchemy expressions and bound parameters; no user-controlled SQL execution path was found.
- **Website SSRF:** only HTTP/HTTPS without URL credentials is accepted; DNS results are checked for private/loopback/link-local/reserved addresses, connections are pinned to validated IPs, redirects are revalidated, HTTPS downgrade is rejected, and response size/redirect count are bounded.
- **Logs/errors/processes:** CLI/MCP errors sanitize provider/backend bodies; no shell/process execution endpoint was found. Avoid logging bearer tokens or provider credentials at ingress.
- **High/critical findings:** none found in this review. Existing limits include browser-readable `sessionStorage` tokens, no MFA/federation/password reset, stale revocation rows not pruned, and no application login rate limiter.

## Test and build results

Run with the existing project environment at `D:\IncidentForce\.venv\Scripts\python.exe` (Python 3.11.0):

- `D:\IncidentForce\.venv\Scripts\python.exe -m pytest backend/tests -q` — **322 passed**, 40.22 seconds, **11 warnings**.
- Warning breakdown: two Starlette deprecations (`python_multipart` import and AnyIO `BlockingPortal` alias), four SQLAlchemy identity-conflict warnings in constraint tests, and five Alembic `path_separator` deprecations.
- `npx tsc -b` — passed, no TypeScript errors.
- `npm run build` — passed; Vite transformed 2,244 modules.
- `git diff --check` — passed.

The suite covers authentication/RBAC/team scoping, notifications, incident deduplication/idempotency, sessions, website SSRF and lifecycle, Relate/outbox, approvals, audit/reports, AI advisory endpoints, CLI, and MCP tools. Tests use mocked provider HTTP where applicable; the run did not call OpenRouter.

## Live verification

- In-process `TestClient` with isolated temporary SQLite and `:memory:` Relate: `/health` returned `healthy`, Relate reported `available`, initial-owner registration returned 201, authenticated `GET /api/v1/incidents` returned 200, and configured CORS preflight returned 200.
- A real Uvicorn process was attempted on `127.0.0.1:8000` with isolated temporary SQLite and in-memory Relate. It exited after the Alembic upgrade messages, before serving health; no traceback or useful exit code was captured. Do not treat TestClient verification as proof of process-level HTTP availability.
- Frontend dev-server proxy could not be verified against a running backend because the Uvicorn process did not remain up. The Vite production build passed and the Vite config proxies `/api` and `/health` to local backend port 8000.
- No live OpenRouter request was made. Relate was exercised locally in memory; persistent-store deployment/restore was not tested here.

## Deployment instructions

### Environment

Copy `.env.example` to `.env`, keep it out of Git, and generate a private JWT signing key:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Required for authenticated operation:

- `INCIDENTFORCE_SECRET_KEY` — generated private secret, at least 32 characters.
- `SQLITE_DB_PATH` — persistent SQLite file path.
- `INCIDENTFORCE_RELATE_STORE` — persistent `.rl` path; `RELATE_STORE_PATH` is a supported legacy alias.
- `INCIDENTFORCE_CORS_ORIGINS` — comma-separated exact frontend origins when cross-origin; localhost origins are the development default.
- `INCIDENTFORCE_ACCESS_TOKEN_MINUTES` — optional, default 480, allowed 5–1440.

Optional AI variables: `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `OPENROUTER_BASE_URL`, and `OPENROUTER_TIMEOUT`. Keep `OPENROUTER_API_KEY` on the backend only. CLI/MCP clients can use `INCIDENTFORCE_API_URL`, `INCIDENTFORCE_API_TOKEN`, `INCIDENTFORCE_TEAM_ID`, and `INCIDENTFORCE_TIMEOUT`.

### Migrations and backend

From the repository root, activate `.venv`, install `backend/requirements.txt`, and install the editable project (`python -m pip install -e .`). The app applies Alembic `upgrade head` during startup using `SQLITE_DB_PATH`. To run it manually after loading `.env`:

```powershell
python -c "from dotenv import load_dotenv; load_dotenv(); from backend.app.migrations import upgrade_database; upgrade_database()"
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --workers 1 --env-file .env
```

Use one backend process/worker per Relate store. Relate is embedded and enforces a single writer. Bootstrap the initial owner through a trusted network before opening the deployment.

### Frontend and ingress

Run `npm ci`, `npx tsc -b`, and `npm run build` in `frontend`; host `frontend/dist` as static files. For same-origin hosting, reverse proxy `/api/*` and `/health` to the backend and keep `VITE_API_BASE` empty. For separate frontend/backend origins, set `VITE_API_BASE` at build time and list the exact frontend origin in `INCIDENTFORCE_CORS_ORIGINS`. Never put secrets in Vite variables.

Configure HTTPS and edge rate limits for login, registration/bootstrap, and invitation acceptance. Limits must be shared across workers. Restrict API ingress to trusted clients. `/health` is public and reports SQLite plus Relate sync state.

### Storage and recovery

Keep SQLite and Relate files on persistent, access-restricted storage. Stop the application cleanly before backing up both stores so the SQLite transaction state and Relate WAL are flushed. Store backups away from the web root and test restores periodically. Preserve the SQLite database and Relate store together as one recovery point; startup runs migrations, so take a backup before upgrading.

## Docker and limitations

No Dockerfile or Compose configuration exists. Docker CLI 29.1.3 is installed, but its user config access produced an access-denied warning; no Docker engine build/run was verified. No Docker setup was added: the documented single-process host deployment preserves the embedded Relate writer model without introducing additional services.

The application has no application-level login throttling, email invitation delivery, MFA, federation, or password reset. OpenRouter and persistent Relate connectivity are deployment-dependent and were not externally verified. The health route is a simple operational signal, not a complete dependency/readiness probe for provider services.

## Git safety

No commit or push was made. The named unrelated untracked files (`backend/check_middleware.py`, `build_errors.txt`, `build_output.txt`, `frontend/src/assets/`, and `summary.txt`) were preserved. See the final response for the exact current `git status --short`.
