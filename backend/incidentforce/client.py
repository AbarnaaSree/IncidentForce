"""One bounded, validated HTTP client shared by the CLI and MCP tools."""

from __future__ import annotations

import re
from typing import Any, Literal
from urllib.parse import quote

import httpx

from .config import ClientConfig


MAX_HTTP_RESPONSE_BYTES = 2_000_000
MAX_LIST_LIMIT = 100
MAX_SESSION_LOG_LIMIT = 500
MAX_OFFSET = 1_000_000
_SAFE_CODE = re.compile(r"^[a-zA-Z0-9_.-]{1,64}$")


class ApiError(RuntimeError):
    """Sanitized error returned by the IncidentForce API client."""

    def __init__(self, message: str, *, status_code: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code or (f"http_{status_code}" if status_code is not None else "api_error")


class ClientInputError(ValueError):
    """Invalid client arguments rejected before making an HTTP request."""


class IncidentForceClient:
    def __init__(
        self,
        config: ClientConfig | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config or ClientConfig.from_env()
        headers = {"Accept": "application/json"}
        if self.config.api_token:
            headers["Authorization"] = f"Bearer {self.config.api_token}"
        if self.config.team_id:
            headers["X-IncidentForce-Team"] = self.config.team_id
        self._http = httpx.Client(
            base_url=self.config.api_url,
            timeout=httpx.Timeout(self.config.timeout),
            transport=transport,
            follow_redirects=False,
            headers=headers,
        )

    def __enter__(self) -> "IncidentForceClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        expected: Literal["object", "list"] = "object",
    ) -> dict[str, Any] | list[Any]:
        try:
            response = self._http.request(method, path, params=params, json=json_body)
        except httpx.TimeoutException:
            raise ApiError("IncidentForce API request timed out. Check backend health or increase INCIDENTFORCE_TIMEOUT.", code="request_timeout") from None
        except httpx.ConnectError:
            raise ApiError(
                f"Cannot connect to IncidentForce API at {self.config.api_url}. Ensure the backend is running and INCIDENTFORCE_API_URL is correct.",
                code="backend_unavailable",
            ) from None
        except httpx.RequestError:
            raise ApiError("Could not complete the IncidentForce API request. Check the backend URL and network connection.", code="request_failed") from None

        if len(response.content) > MAX_HTTP_RESPONSE_BYTES:
            raise ApiError("IncidentForce API response exceeded the 2 MB client limit.", status_code=response.status_code, code="response_too_large")

        if not response.is_success:
            raise self._http_error(response)

        content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json" and not content_type.endswith("+json"):
            raise ApiError(
                f"IncidentForce API returned an unexpected content type ({content_type or 'missing'}).",
                status_code=response.status_code,
                code="invalid_content_type",
            )
        try:
            payload = response.json()
        except ValueError:
            raise ApiError("IncidentForce API returned invalid JSON.", status_code=response.status_code, code="invalid_json") from None

        if expected == "list" and not isinstance(payload, list):
            raise ApiError("IncidentForce API returned an unexpected response structure; expected a list.", status_code=response.status_code, code="unexpected_response")
        if expected == "object" and not isinstance(payload, dict):
            raise ApiError("IncidentForce API returned an unexpected response structure; expected an object.", status_code=response.status_code, code="unexpected_response")
        return payload

    @staticmethod
    def _http_error(response: httpx.Response) -> ApiError:
        code: str | None = None
        try:
            payload = response.json()
            detail = payload.get("detail") if isinstance(payload, dict) else None
            if isinstance(detail, dict):
                raw_code = detail.get("code")
                if isinstance(raw_code, str) and _SAFE_CODE.fullmatch(raw_code):
                    code = raw_code
            if code is None and isinstance(payload, dict):
                raw_code = payload.get("code")
                if isinstance(raw_code, str) and _SAFE_CODE.fullmatch(raw_code):
                    code = raw_code
        except ValueError:
            pass

        status = response.status_code
        messages = {
            400: "The backend rejected the request.",
            401: "The backend requires authentication, which this client has not configured.",
            403: "The backend denied the request.",
            404: "The requested IncidentForce resource was not found.",
            409: "The request conflicts with current backend state.",
            422: "The backend rejected the request parameters.",
            429: "The backend is rate limiting requests. Retry later.",
        }
        message = messages.get(status, "The IncidentForce backend returned an internal error." if status >= 500 else "The IncidentForce backend rejected the request.")
        safe_code = code or f"http_{status}"
        return ApiError(f"{message} (HTTP {status}, {safe_code})", status_code=status, code=safe_code)

    @staticmethod
    def _id(value: str, name: str) -> str:
        if not isinstance(value, str) or not value.strip() or len(value) > 64:
            raise ClientInputError(f"{name} must contain 1 to 64 non-whitespace characters.")
        clean = value.strip()
        if "/" in clean or "\\" in clean or any(ord(char) < 32 for char in clean):
            raise ClientInputError(f"{name} must not contain path separators or control characters.")
        return quote(clean, safe="")

    @staticmethod
    def _page(skip: int, limit: int, *, max_limit: int = MAX_LIST_LIMIT) -> dict[str, int]:
        if isinstance(skip, bool) or not isinstance(skip, int) or not 0 <= skip <= MAX_OFFSET:
            raise ClientInputError(f"skip must be between 0 and {MAX_OFFSET}.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= max_limit:
            raise ClientInputError(f"limit must be between 1 and {max_limit}.")
        return {"skip": skip, "limit": limit}

    def health(self) -> dict[str, Any]:
        return self.request("GET", "/health")  # type: ignore[return-value]

    def list_incidents(self, *, skip: int = 0, limit: int = 50, status: str | None = None, severity: str | None = None, service_id: str | None = None) -> list[Any]:
        params: dict[str, Any] = self._page(skip, limit)
        for key, value in (("status", status), ("severity", severity), ("service_id", service_id)):
            if value is not None:
                params[key] = value
        return self.request("GET", "/api/v1/incidents", params=params, expected="list")  # type: ignore[return-value]

    def get_incident(self, incident_id: str) -> dict[str, Any]:
        return self.request("GET", f"/api/v1/incidents/{self._id(incident_id, 'incident_id')}")  # type: ignore[return-value]

    def get_incident_events(self, incident_id: str) -> list[Any]:
        return self.request("GET", f"/api/v1/incidents/{self._id(incident_id, 'incident_id')}/events", expected="list")  # type: ignore[return-value]

    def list_sessions(self, *, skip: int = 0, limit: int = 50, status: str | None = None, agent_type: str | None = None, incident_id: str | None = None) -> list[Any]:
        params: dict[str, Any] = self._page(skip, limit)
        for key, value in (("status", status), ("agent_type", agent_type), ("incident_id", incident_id)):
            if value is not None:
                params[key] = value
        return self.request("GET", "/api/v1/sessions", params=params, expected="list")  # type: ignore[return-value]

    def get_session(self, session_id: str) -> dict[str, Any]:
        return self.request("GET", f"/api/v1/sessions/{self._id(session_id, 'session_id')}")  # type: ignore[return-value]

    def get_session_logs(self, session_id: str, *, skip: int = 0, limit: int = 100) -> list[Any]:
        params = self._page(skip, limit, max_limit=MAX_SESSION_LOG_LIMIT)
        return self.request("GET", f"/api/v1/sessions/{self._id(session_id, 'session_id')}/logs", params=params, expected="list")  # type: ignore[return-value]

    def get_session_report(self, session_id: str) -> dict[str, Any]:
        return self.request("GET", f"/api/v1/sessions/{self._id(session_id, 'session_id')}/report")  # type: ignore[return-value]

    def list_websites(self, *, skip: int = 0, limit: int = 50, enabled: bool | None = None) -> list[Any]:
        params: dict[str, Any] = self._page(skip, limit)
        if enabled is not None:
            params["enabled"] = enabled
        return self.request("GET", "/api/v1/websites", params=params, expected="list")  # type: ignore[return-value]

    def get_website(self, website_id: str) -> dict[str, Any]:
        return self.request("GET", f"/api/v1/websites/{self._id(website_id, 'website_id')}")  # type: ignore[return-value]

    def get_website_checks(self, website_id: str, *, skip: int = 0, limit: int = 50) -> list[Any]:
        params = self._page(skip, limit)
        return self.request("GET", f"/api/v1/websites/{self._id(website_id, 'website_id')}/checks", params=params, expected="list")  # type: ignore[return-value]

    def list_capabilities(self, *, agent_type: str | None = None, enabled_only: bool = False) -> list[Any]:
        params: dict[str, Any] = {"enabled_only": enabled_only}
        if agent_type is not None:
            params["agent_type"] = agent_type
        return self.request("GET", "/api/v1/capabilities", params=params, expected="list")  # type: ignore[return-value]

    def get_capability(self, capability_id: str) -> dict[str, Any]:
        return self.request("GET", f"/api/v1/capabilities/{self._id(capability_id, 'capability_id')}")  # type: ignore[return-value]

    def list_agent_types(self) -> list[Any]:
        return self.request("GET", "/api/v1/capabilities/agents", expected="list")  # type: ignore[return-value]

    def get_agent_type(self, agent_type: str) -> dict[str, Any]:
        return self.request("GET", f"/api/v1/capabilities/agents/{self._id(agent_type, 'agent_type')}")  # type: ignore[return-value]

    def ai_chat(self, message: str, *, incident_id: str | None = None) -> dict[str, Any]:
        if not isinstance(message, str) or not message.strip() or len(message) > 4000:
            raise ClientInputError("message must contain 1 to 4,000 non-whitespace characters.")
        body: dict[str, Any] = {"message": message.strip()}
        if incident_id is not None:
            self._id(incident_id, "incident_id")
            body["incident_id"] = incident_id.strip()
        return self.request("POST", "/api/v1/ai/chat", json_body=body)

    def investigate_incident(self, incident_id: str) -> dict[str, Any]:
        safe_id = self._id(incident_id, "incident_id")
        return self.request("POST", f"/api/v1/ai/incidents/{safe_id}/investigate")  # type: ignore[return-value]
