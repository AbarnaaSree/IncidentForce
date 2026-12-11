"""Website health-check service for IncidentForce M5.

Provides SSRF-protected HTTP/HTTPS health checking using Python's
``http.client`` with IP-pinned connections. Every DNS resolution is
inspected and the actual TCP connection is made directly to a previously
validated, globally-routable IP address while preserving the original
hostname for SNI, certificate verification, and the HTTP ``Host`` header.

All graph synchronization is delegated to the existing M2 GraphSyncOutbox
and the dedicated graph-writer thread; this module never opens a Relate
connection.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import socket
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urljoin, urlsplit

import http.client

from ..models import Website, WebsiteCheck
from ..database import SessionLocal
from .ingestion import (
    create_incident,
    detect_duplicate_by_fingerprint,
    log_incident_event,
)
from .audit import log_status_changed
from ..schemas import IncidentCreate

logger = logging.getLogger(__name__)


ALLOWED_SCHEMES = {"http", "https"}
MAX_REDIRECTS = 5
MAX_RESPONSE_BYTES = 1_000_000

# A website must fail this many consecutive checks before an incident is
# created. Transient single failures are recorded as checks but do not
# create excessive incidents (fingerprint de-duplication prevents repeats).
FAILURE_THRESHOLD = 2

# Stable, website-specific fingerprint source for incident de-duplication.
INCIDENT_SOURCE = "website_monitoring"


# --------------------------------------------------------------------------- #
# Pinned connections                                                          #
# --------------------------------------------------------------------------- #

class PinnedHTTPConnection(http.client.HTTPConnection):
    """HTTP connection pinned to a previously validated IP address.

    The constructor receives the original hostname (for the ``Host`` header)
    and a separately validated IP address. ``connect()`` opens the TCP
    connection directly to that IP - the hostname is never resolved again.
    """

    def __init__(self, host: str, port: int, ip: str, timeout: float):
        super().__init__(host, port=port, timeout=timeout)
        self._pinned_ip = ip

    def connect(self) -> None:  # noqa: D102
        self.sock = socket.create_connection(
            (self._pinned_ip, self.port),
            timeout=self.timeout,
        )


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection pinned to a validated IP while verifying the
    original hostname.

    The TCP connection is made to the validated IP, but TLS SNI and
    certificate verification use the original hostname (``self.host``),
    so the presented certificate is checked against the URL's hostname,
    not the IP address.
    """

    def __init__(self, host: str, port: int, ip: str, timeout: float):
        super().__init__(host, port=port, timeout=timeout)
        self._pinned_ip = ip

    def connect(self) -> None:  # noqa: D102
        raw_socket = socket.create_connection(
            (self._pinned_ip, self.port),
            timeout=self.timeout,
        )
        try:
            self.sock = self._context.wrap_socket(
                raw_socket,
                server_hostname=self.host,
            )
        except Exception:
            raw_socket.close()
            raise


@dataclass
class CheckResult:
    available: bool
    status_code: Optional[int]
    response_time_ms: Optional[int]
    error_category: Optional[str]
    error_message: Optional[str]


def _is_blocked_ip(ip: str) -> bool:
    """Return True if an IP address must not be connected to.

    Blocks loopback, private, link-local, multicast, reserved and
    unspecified addresses (IPv4 and IPv6) plus known cloud metadata
    endpoints. Only globally routable addresses are allowed.
    """
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True
    if (
        addr.is_loopback
        or addr.is_private
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    ):
        return True
    # Explicit cloud metadata endpoints (defence in depth; most are already
    # covered by is_link_local/is_private above).
    if str(addr) in {"169.254.169.254", "100.100.100.200"}:
        return True
    return False


def _resolve_ips(hostname: str, port: int) -> set[str]:
    """Resolve a hostname and return the set of resolved IP addresses.

    Raises ValueError on DNS failure or if any resolved address is blocked.
    Every returned address is inspected - a single private address rejects
    the entire destination (mixed public/private DNS answers are rejected).
    """
    try:
        infos = socket.getaddrinfo(
            hostname, port, type=socket.SOCK_STREAM
        )
    except socket.gaierror:
        raise ValueError("DNS resolution failed")
    ips = {info[4][0] for info in infos if info[4]}
    if not ips:
        raise ValueError("DNS resolution failed")
    for ip in ips:
        if _is_blocked_ip(ip):
            raise ValueError("Blocked destination address")
    return ips


def validate_url(url: str) -> None:
    """Fully validate a monitoring URL.

    Raises ValueError if the URL is unsafe or cannot be resolved to a
    globally-routable destination. Called when a website is registered or
    updated so unsafe destinations are rejected before monitoring begins.
    """
    parsed = urlsplit(url)

    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise ValueError("Unsupported URL scheme")

    if not parsed.hostname:
        raise ValueError("Missing hostname")

    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL credentials are not allowed")

    try:
        port = parsed.port or (
            443 if parsed.scheme.lower() == "https" else 80
        )
    except ValueError:
        raise ValueError("Invalid URL port")

    if not 1 <= port <= 65535:
        raise ValueError("Invalid URL port")

    _resolve_ips(parsed.hostname, port)



def _categorize_error(exc: BaseException) -> tuple[str, str]:
    """Map an exception to a meaningful error category and message."""
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "timeout", "Request timed out"
    if isinstance(exc, socket.gaierror):
        return "dns_error", "DNS resolution failed"
    if isinstance(exc, ssl.SSLError):
        return "tls_error", "TLS/certificate failure"
    if isinstance(exc, ValueError):
        message = str(exc)
        if "size limit" in message:
            return "oversized_response", "Response body exceeds size limit"
        return "validation_error", message
    if isinstance(exc, http.client.HTTPException):
        return "connection_error", "HTTP protocol error"
    if isinstance(exc, OSError):
        return "connection_error", "Connection failed"
    return "connection_error", "Connection failed"


def perform_check(website: Website) -> CheckResult:
    """Perform a single health check without touching the database.

    No SQLAlchemy session is held during the network request. Redirects are
    handled manually (http.client never follows them automatically) and each
    redirect destination is re-validated before connecting.
    """
    expected_statuses = website.expected_status_codes or [200]
    start = datetime.now(timezone.utc)
    current_url = website.url

    try:
        for redirect_count in range(MAX_REDIRECTS + 1):
            status_code, location, content = _request_pinned(
                current_url,
                website.timeout_seconds,
            )

            if status_code in {301, 302, 303, 307, 308}:
                if not location:
                    raise ValueError("Redirect without Location header")

                next_url = urljoin(current_url, location)

                old_scheme = urlsplit(current_url).scheme.lower()
                new_scheme = urlsplit(next_url).scheme.lower()

                if old_scheme == "https" and new_scheme == "http":
                    raise ValueError("HTTPS to HTTP redirect is not allowed")

                if redirect_count == MAX_REDIRECTS:
                    return CheckResult(
                        False, status_code, None,
                        "too_many_redirects", "Too many redirects",
                    )

                current_url = next_url
                continue

            elapsed = int(
                (datetime.now(timezone.utc) - start).total_seconds() * 1000
            )

            if website.expected_content:
                text_content = content.decode("utf-8", errors="replace")
                if website.expected_content not in text_content:
                    return CheckResult(
                        False, status_code, elapsed,
                        "content_mismatch", "Expected content not found",
                    )

            if status_code not in expected_statuses:
                return CheckResult(
                    False, status_code, elapsed,
                    "unexpected_status",
                    f"Unexpected status {status_code}",
                )

            return CheckResult(
                True, status_code, elapsed, None, None
            )

        return CheckResult(
            False, None, None,
            "too_many_redirects", "Too many redirects",
        )

    except (socket.timeout, TimeoutError):
        elapsed = int(
            (datetime.now(timezone.utc) - start).total_seconds() * 1000
        )
        return CheckResult(
            False, None, elapsed, "timeout", "Request timed out"
        )
    except (OSError, ssl.SSLError, http.client.HTTPException, ValueError) as exc:
        elapsed = int(
            (datetime.now(timezone.utc) - start).total_seconds() * 1000
        )
        category, message = _categorize_error(exc)
        return CheckResult(False, None, elapsed, category, message)



def record_check(website: Website, result: CheckResult, db=None) -> WebsiteCheck:
    """Persist a check result and update the website's status."""
    if db is None:
        db = SessionLocal()
        close = True
    else:
        close = False

    try:
        now = datetime.now(timezone.utc)

        check = WebsiteCheck(
            website_id=website.id,
            checked_at=now,
            status_code=result.status_code,
            response_time_ms=result.response_time_ms,
            available=result.available,
            error_category=result.error_category,
            error_message=result.error_message,
        )

        db.add(check)

        w = db.get(Website, website.id)

        if w is not None:
            w.status = "healthy" if result.available else "unhealthy"
            w.last_check_at = now

            if result.available:
                w.last_success_at = now

        db.commit()
        db.refresh(check)

        return check

    finally:
        if close:
            db.close()





def check_website(db: Any, website: Website) -> CheckResult:
    """Run a health check and persist the result using ``db``.

    The network request happens before any database work for this check, so
    no session is held open during the network request.
    """
    result = perform_check(website)
    return process_check_result(db, website, result)


def run_health_check(website: Website) -> CheckResult:
    """Run a full health check with a short-lived database session.

    Convenience wrapper used by the scheduler and manual check path. The
    database session is only opened after the network request completes.
    """
    result = perform_check(website)  # network: no session open
    db = SessionLocal()
    try:
        w = db.get(Website, website.id)
        if w is None:
            return result
        return process_check_result(db, w, result)
    finally:
        db.close()



# --------------------------------------------------------------------------- #
# Incident integration (M2 pipeline)
# --------------------------------------------------------------------------- #

INCIDENT_SOURCE = "website_monitoring"

FAILURE_THRESHOLD = 2


INCIDENT_TRANSITIONS = {
    "detected": {"acknowledged", "investigating", "failed"},
    "acknowledged": {"investigating", "failed"},
    "investigating": {"identified", "failed"},
    "identified": {"awaiting_approval", "failed"},
    "awaiting_approval": {"resolving", "investigating"},
    "resolving": {"resolved", "failed"},
    "resolved": set(),
    "failed": {"detected"},
}


def _failure_episode_start(
    db: Any,
    website: Website,
    exclude_check_id: Optional[str] = None,
) -> tuple[int, Optional[str]]:
    """Return the consecutive failure count and first check ID of the episode.

    Checks are ordered by their explicitly recorded timestamps.
    """
    from sqlalchemy import select, desc
    from ..models import WebsiteCheck

    stmt = (
        select(WebsiteCheck)
        .where(WebsiteCheck.website_id == website.id)
    )

    if exclude_check_id is not None:
        stmt = stmt.where(WebsiteCheck.id != exclude_check_id)

    checks = db.execute(
        stmt.order_by(
            desc(WebsiteCheck.checked_at),
            desc(WebsiteCheck.id),
        )
    ).scalars().all()

    count = 0
    first_failed_check_id = None

    for check in checks:
        if check.available:
            break

        count += 1
        first_failed_check_id = check.id

    return count, first_failed_check_id


def _episode_fingerprint(
    website_id: str,
    first_failed_check_id: str,
) -> str:
    """Generate a unique fingerprint for one continuous outage episode."""
    combined = (
        f"{INCIDENT_SOURCE}|{website_id}|"
        f"{first_failed_check_id}|availability"
    )

    return hashlib.sha256(
        combined.encode("utf-8")
    ).hexdigest()


def _consecutive_failures(db: Any, website: Website) -> int:
    """Count consecutive failed checks ending with the latest check."""
    count, _ = _failure_episode_start(db, website)
    return count


def _find_open_incident(
    db: Any,
    website: Website,
    exclude_check_id: Optional[str] = None,
):
    """Find the incident associated with the latest failure episode."""
    count, first_failed_check_id = _failure_episode_start(
        db,
        website,
        exclude_check_id=exclude_check_id,
    )

    if count == 0 or first_failed_check_id is None:
        return None

    fingerprint = _episode_fingerprint(
        str(website.id),
        str(first_failed_check_id),
    )

    incident = detect_duplicate_by_fingerprint(db, fingerprint)

    if incident is None or incident.status == "resolved":
        return None

    return incident


def _transition_incident_status(
    db: Any,
    incident,
    new_status: str,
    actor: str = "system",
) -> None:
    """Transition an incident through a validated lifecycle step."""
    previous_status = incident.status

    if new_status not in INCIDENT_TRANSITIONS.get(previous_status, set()):
        raise ValueError(
            f"Invalid incident transition from '{previous_status}' "
            f"to '{new_status}'"
        )

    incident.status = new_status
    incident.updated_at = datetime.now(timezone.utc)

    if new_status == "resolved":
        incident.resolved_at = datetime.now(timezone.utc)

    log_status_changed(
        db,
        incident,
        previous_status,
        new_status,
        actor=actor,
    )

    from ..models import GraphSyncOutbox

    db.add(
        GraphSyncOutbox(
            incident_id=str(incident.id),
            operation="create_node",
            target_table="Incident",
            target_id=str(incident.id),
            payload={
                "label": "Incident",
                "properties": {
                    "id": str(incident.id),
                    "fingerprint": incident.fingerprint,
                    "status": incident.status,
                    "title": incident.title,
                    "source": incident.source,
                    "updated_at": str(incident.updated_at),
                },
            },
        )
    )

    db.commit()
    db.refresh(incident)



def _resolve_incident(
    db: Any,
    incident,
    actor: str = "system",
) -> None:
    """Resolve an incident using validated lifecycle transitions."""

    resolution_path = {
        "detected": "acknowledged",
        "acknowledged": "investigating",
        "investigating": "identified",
        "identified": "awaiting_approval",
        "awaiting_approval": "resolving",
        "resolving": "resolved",
    }

    visited = set()

    while incident.status != "resolved":
        current = incident.status

        if current in visited:
            raise ValueError(
                f"Incident resolution cycle detected at '{current}'"
            )

        visited.add(current)

        next_status = resolution_path.get(current)

        if next_status is None:
            raise ValueError(
                f"No automatic resolution path from '{current}'"
            )

        _transition_incident_status(
            db,
            incident,
            next_status,
            actor=actor,
        )



def _ensure_incident(
    db: Any,
    website: Website,
    result: CheckResult,
):
    """Create or reuse an incident for the current failure episode."""
    failure_count, first_failed_check_id = _failure_episode_start(
        db,
        website,
    )

    if (
        failure_count < FAILURE_THRESHOLD
        or first_failed_check_id is None
    ):
        return None

    fingerprint = _episode_fingerprint(
        str(website.id),
        str(first_failed_check_id),
    )

    existing = detect_duplicate_by_fingerprint(
        db,
        fingerprint,
    )

    if existing is not None:
        log_incident_event(
            db,
            str(existing.id),
            "website_check_failure",
            actor="system",
            payload={
                "website_id": str(website.id),
                "website_name": website.name,
                "website_url": website.url,
                "episode_fingerprint": fingerprint,
                "first_failed_check_id": str(first_failed_check_id),
                "error_category": result.error_category,
                "error_message": result.error_message,
                "status_code": result.status_code,
                "response_time_ms": result.response_time_ms,
            },
        )

        db.commit()
        return existing

    incident_data = IncidentCreate(
        source=INCIDENT_SOURCE,
        title=f"Website unavailable: {website.name}",
        description=(
            f"Website monitoring detected {website.url} is unavailable "
            f"({result.error_category or 'failure'})."
        ),
        service_id=None,
        severity="high",
        priority="high",
    )

    created = create_incident(
        db,
        incident_data,
        actor="system",
        fingerprint_override=fingerprint,
        team_id_override=website.team_id,
    )

    incident = created["incident"]

    log_incident_event(
        db,
        str(incident.id),
        "website_check_failure",
        actor="system",
        payload={
            "website_id": str(website.id),
            "website_name": website.name,
            "website_url": website.url,
            "episode_fingerprint": fingerprint,
            "first_failed_check_id": str(first_failed_check_id),
            "error_category": result.error_category,
            "error_message": result.error_message,
            "status_code": result.status_code,
            "response_time_ms": result.response_time_ms,
        },
    )

    db.commit()

    return incident


def process_check_result(
    db: Any,
    website: Website,
    result: CheckResult,
) -> CheckResult:
    """Persist a health check and manage its incident lifecycle."""
    previous_status = website.status
    check = record_check(website, result, db=db)
    new_status = "healthy" if result.available else "unhealthy"
    if website.team_id and previous_status != new_status:
        from .governance import audit_action, notify_team
        transition = "reconnected" if result.available else "offline"
        audit_action(db, team_id=website.team_id, actor_id=None, action=f"website.{transition}", resource_type="website", resource_id=website.id, metadata={"status": new_status})
        notify_team(db, team_id=website.team_id, kind=f"website_{transition}", title=f"Website {transition}", body=f"{website.name} is {new_status}.", resource_type="website", resource_id=website.id, dedupe_key=f"website:{website.id}:check:{check.id}:{transition}")
        db.commit()

    if result.available:
        # Exclude the current successful check so we can identify
        # the failure episode immediately preceding recovery.
        incident = _find_open_incident(
            db,
            website,
            exclude_check_id=check.id,
        )

        if incident is not None:
            try:
                _resolve_incident(
                    db,
                    incident,
                    actor="system",
                )

                log_incident_event(
                    db,
                    str(incident.id),
                    "website_check_recovery",
                    actor="system",
                    payload={
                        "website_id": str(website.id),
                        "website_name": website.name,
                        "website_url": website.url,
                        "status_code": result.status_code,
                        "response_time_ms": result.response_time_ms,
                    },
                )

                db.commit()

            except Exception:
                db.rollback()

                logger.exception(
                    "Failed to resolve incident for website %s",
                    website.id,
                )

    else:
        _ensure_incident(db, website, result)

    return result



def _website_fingerprint(website_id: str) -> str:
    """Stable, website-specific incident fingerprint for de-duplication."""
    combined = f"{INCIDENT_SOURCE}|{website_id}|availability"
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()



def resolve_public_destination(url: str) -> tuple[str, int, str, str]:
    """Validate a URL and return ``(hostname, port, scheme, public_ip)``.

    The returned ``public_ip`` is one validated, globally-routable address
    chosen from all resolved addresses. The caller must connect directly to
    this IP (see :class:`PinnedHTTPConnection` / :class:`PinnedHTTPSConnection`)
    and must not resolve the hostname again.
    """
    parsed = urlsplit(url)

    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise ValueError("Unsupported URL scheme")

    if not parsed.hostname:
        raise ValueError("Missing hostname")

    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL credentials are not allowed")

    try:
        port = parsed.port or (
            443 if parsed.scheme.lower() == "https" else 80
        )
    except ValueError:
        raise ValueError("Invalid URL port")

    if not 1 <= port <= 65535:
        raise ValueError("Invalid URL port")

    hostname = parsed.hostname
    ips = _resolve_ips(hostname, port)

    # Pin the connection to one validated address. Sorting makes the choice
    # deterministic; every address has already been validated as global.
    public_ip = sorted(ips)[0]

    return hostname, port, parsed.scheme.lower(), public_ip


def _request_pinned(
    url: str,
    timeout: float,
) -> tuple[int, Optional[str], bytes]:
    """Make a GET request using only a previously validated destination IP."""

    hostname, port, scheme, ip = resolve_public_destination(url)
    parsed = urlsplit(url)

    if scheme == "https":
        connection = PinnedHTTPSConnection(hostname, port, ip, timeout)
    else:
        connection = PinnedHTTPConnection(hostname, port, ip, timeout)

    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query

    host_header = f"[{hostname}]" if ":" in hostname else hostname
    default_port = 443 if scheme == "https" else 80

    if port != default_port:
        host_header = f"{host_header}:{port}"

    try:
        connection.request(
            "GET",
            path,
            headers={
                "Host": host_header,
                "Connection": "close",
                "User-Agent": "IncidentForce-Monitor/1.0",
                "Accept-Encoding": "identity",
            },
        )

        response = connection.getresponse()

        # Read at most one byte beyond the configured limit.
        body = response.read(MAX_RESPONSE_BYTES + 1)

        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("Response body exceeds size limit")

        return response.status, response.getheader("Location"), body

    finally:
        connection.close()
