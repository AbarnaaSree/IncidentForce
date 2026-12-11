"""Shared environment configuration for the IncidentForce CLI and MCP server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from dotenv import load_dotenv


DEFAULT_API_URL = "http://localhost:8000"
DEFAULT_TIMEOUT = 20.0
MAX_TIMEOUT = 300.0


class ConfigurationError(ValueError):
    """Safe configuration error suitable for a terminal or MCP tool result."""


@dataclass(frozen=True)
class ClientConfig:
    api_url: str = DEFAULT_API_URL
    timeout: float = DEFAULT_TIMEOUT
    api_token: str | None = None
    team_id: str | None = None

    @classmethod
    def from_env(
        cls,
        *,
        api_url: str | None = None,
        timeout: float | None = None,
    ) -> "ClientConfig":
        # Loading is deferred so importing the MCP module never changes process
        # environment. Explicit process variables take precedence over .env.
        load_dotenv(override=False)
        raw_url = api_url if api_url is not None else os.getenv("INCIDENTFORCE_API_URL", DEFAULT_API_URL)
        raw_timeout: str | float = timeout if timeout is not None else os.getenv("INCIDENTFORCE_TIMEOUT", str(DEFAULT_TIMEOUT))

        if not isinstance(raw_url, str) or not raw_url.strip():
            raise ConfigurationError("INCIDENTFORCE_API_URL must be a non-empty HTTP or HTTPS origin.")
        clean_url = raw_url.strip().rstrip("/")
        try:
            parts = urlsplit(clean_url)
            valid_port = parts.port is None or 1 <= parts.port <= 65535
        except ValueError:
            valid_port = False
            parts = urlsplit("")
        if (
            not valid_port
            or parts.scheme.lower() not in {"http", "https"}
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.path not in {"", "/"}
            or parts.query
            or parts.fragment
        ):
            raise ConfigurationError(
                "INCIDENTFORCE_API_URL must be an HTTP or HTTPS origin without credentials, path, query, or fragment."
            )
        normalized_url = f"{parts.scheme.lower()}://{parts.netloc}"

        try:
            parsed_timeout = float(raw_timeout)
        except (TypeError, ValueError):
            raise ConfigurationError("INCIDENTFORCE_TIMEOUT must be a number greater than 0 and at most 300 seconds.") from None
        if not 0 < parsed_timeout <= MAX_TIMEOUT:
            raise ConfigurationError("INCIDENTFORCE_TIMEOUT must be greater than 0 and at most 300 seconds.")

        return cls(
            api_url=normalized_url,
            timeout=parsed_timeout,
            api_token=os.getenv("INCIDENTFORCE_API_TOKEN") or None,
            team_id=os.getenv("INCIDENTFORCE_TEAM_ID") or None,
        )
