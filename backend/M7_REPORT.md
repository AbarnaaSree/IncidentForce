# IncidentForce M7 — OpenRouter AI Assistant

## Architecture

- `services/ai_service.py` contains environment configuration, the OpenRouter-compatible `httpx` client, response validation, prompt construction, and sanitized provider errors.
- `services/ai_context_service.py` provides bounded SQLAlchemy `SELECT` queries for a single incident and explicitly related records. It does not mutate application state.
- `schemas_ai.py` defines Pydantic request and response contracts, input bounds, and evidence-reference structures.
- `api/ai.py` exposes the read-only API using the existing `get_db_session` dependency and the injectable `get_ai_service` dependency.
- `main.py` registers the AI router under the existing `/api/v1` prefix. The app does not require an OpenRouter key to import or start.
- The M6 frontend adds `/ai-assistant`, a sidebar entry, centralized API calls, chat history for the active page conversation, optional incident context, and structured investigation findings.

## Configuration

The root `.env.example` contains placeholders/defaults for:

```dotenv
OPENROUTER_API_KEY=your-openrouter-api-key-here
OPENROUTER_MODEL=openrouter/free
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_TIMEOUT=30
```

The backend reads the root `.env` using the already-installed `python-dotenv` package and does not override values already set in the process environment. The timeout is accepted from 1 to 180 seconds; invalid values fall back to 30 seconds. A missing key returns a `503 ai_not_configured` response only when an AI endpoint is called. The key is used only in the backend `Authorization` header; it is not returned, logged, or sent to the frontend.

## Endpoints

### `POST /api/v1/ai/chat`

Request:

```json
{
  "message": "What evidence should I check next?",
  "conversation_history": [
    {"role": "user", "content": "The database alert is elevated."},
    {"role": "assistant", "content": "Compare the alert with the event timeline."}
  ],
  "incident_id": "<optional-existing-incident-id>"
}
```

`message` is required, nonblank, and at most 4,000 characters. History is optional, limited to 12 messages, each at most 4,000 characters, with roles restricted to `user` and `assistant`. An optional incident ID must identify an existing incident.

Response:

```json
{
  "response": "Compare the alert timestamp with the related incident events…",
  "model": "openrouter/free",
  "usage": {"prompt_tokens": 520, "completion_tokens": 74, "total_tokens": 594},
  "context_summary": "Incident …; 3 events, 1 alert, 1 related session; 4 session logs included (4 total logs); 0 websites and 0 checks linked by explicit event IDs. Graph data was not queried…"
}
```

The response text/model/token counts come from the validated provider response; `context_summary` describes records actually included. Usage is `null` if the provider omits token counts.

### `POST /api/v1/ai/incidents/{incident_id}/investigate`

Returns `incident_id`, `summary`, `confirmed_facts`, `root_cause_hypotheses`, `supporting_evidence`, `recommended_investigation_steps`, `recommended_recovery_actions`, `confidence`, and `limitations`. Facts, hypotheses, and recommendations include `evidence_refs`; each must cite one or more exact IDs from the retrieved context. The API rejects a provider response that cites an ID not in that context. Findings are advisory; this endpoint performs no lifecycle or recovery action.

## Context retrieval and limits

For one incident, the context builder retrieves the incident, its related service, up to 20 newest incident events (returned in time order), up to 20 related alerts, up to 6 linked sessions, and up to 36 latest logs total across those sessions. Session context includes session input/result fields and a bounded report summary with total log count, duration, and an explicit indication when returned log history was truncated. Text and JSON values are clipped to 500 characters when needed.

Website records and up to 3 checks per website are included only when an incident event payload contains an exact `website_id` that resolves to a website row. M5 writes that relationship on website failure/recovery events. The builder does not infer a relationship from matching names, URLs, descriptions, or text. No unrelated incidents or sessions are queried. There is no supported graph-query API in this application, so Relate is not queried and the limitation is disclosed to the model and caller.

All database and conversation content is treated as untrusted evidence. System instructions explicitly prohibit following instructions embedded in evidence. The model receives no tools, database write functions, URL fetcher, shell access, or recovery executor. Structured investigation findings require valid references to retrieved record IDs.

## Error handling

| Condition | HTTP | Code |
|---|---:|---|
| Missing OpenRouter key | 503 | `ai_not_configured` |
| Invalid provider URL configuration | 503 | `ai_invalid_configuration` |
| Missing incident | 404 | `not_found` |
| Invalid request | 422 | FastAPI/Pydantic validation |
| Provider authentication/access error | 502 | `ai_provider_authentication_failed` |
| Provider quota/payment error | 503 | `ai_provider_quota_exceeded` |
| Provider rate limit | 429 | `ai_provider_rate_limited` |
| Provider timeout | 504 | `ai_provider_timeout` |
| Network/provider server failure | 502 | `ai_provider_unavailable` / `ai_provider_server_error` |
| Malformed or ungrounded provider output | 502 | `ai_invalid_provider_response`, `ai_invalid_investigation_response`, or `ai_ungrounded_investigation_response` |

Provider response bodies, raw exception details, and credentials are never copied into API errors.

## Tests and build

Final verification performed on 2026-12-11:

- Focused AI suite: `python -m pytest backend/tests/test_ai.py -v` — 30 passed.
- Full backend suite: `python -m pytest backend/tests -v` — 230 passed in 31.92s.
- Frontend TypeScript: `npx tsc -b` — passed with no errors.
- Frontend production build: `npm run build` — passed (Vite 8.4.2; 2,241 modules transformed).
- `git diff --check` — passed with no whitespace errors.

Tests use `httpx.MockTransport`; no real OpenRouter request or API key was used. Browser verification was not performed; frontend behavior was checked by TypeScript compilation and production build. The backend suite emitted five warnings (one dependency deprecation and four existing SQLAlchemy identity-conflict warnings).

## Known limitations

- A live OpenRouter inference request was not part of mocked-provider verification. Runtime calls require a valid configured OpenRouter key, available model/provider capacity, and network access.
- `openrouter/free` availability and provider routing are controlled by OpenRouter and may vary.
- Conversation history is held in the active frontend page and supplied by the client; this milestone does not persist conversations server-side.
- The application has no graph-query API and does not include graph context in AI requests.
- The application has no approval/action API. Recovery steps are text recommendations only and require human review.
- Existing backend authentication/authorization limitations are unchanged; this feature does not create an authorization boundary.
