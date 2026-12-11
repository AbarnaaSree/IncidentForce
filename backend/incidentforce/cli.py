"""IncidentForce operator CLI."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Callable, TypeVar

import typer

from . import __version__
from .client import ApiError, ClientInputError, IncidentForceClient
from .config import ClientConfig, ConfigurationError
from .output import emit


app = typer.Typer(
    name="incidentforce",
    help="Read and investigate operational data from an IncidentForce backend.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
incidents_app = typer.Typer(help="List and inspect incidents.", no_args_is_help=True)
sessions_app = typer.Typer(help="Inspect agent sessions, logs and reports.", no_args_is_help=True)
websites_app = typer.Typer(help="Inspect registered website monitors and checks.", no_args_is_help=True)
capabilities_app = typer.Typer(help="Inspect registered agent capabilities and types.", no_args_is_help=True)
ai_app = typer.Typer(help="Use the advisory IncidentForce AI assistant.", no_args_is_help=True)


@dataclass(frozen=True)
class CLIContext:
    config: ClientConfig
    json_output: bool


def _version_option(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


def _validate_identifier(value: str) -> str:
    if not value.strip() or len(value) > 64 or "/" in value or "\\" in value or any(ord(char) < 32 for char in value):
        raise typer.BadParameter("must contain 1 to 64 characters and no path separators or control characters")
    return value


def _validate_message(value: str | None) -> str | None:
    if value is not None and (not value.strip() or len(value) > 4000):
        raise typer.BadParameter("must contain 1 to 4,000 non-whitespace characters")
    return value


CLIIdentifier = Annotated[str, typer.Argument(callback=_validate_identifier, help="Exact resource ID returned by the backend.")]


@app.callback()
def root(
    ctx: typer.Context,
    json_output: Annotated[bool, typer.Option("--json", help="Print machine-readable JSON.")] = False,
    api_url: Annotated[str | None, typer.Option("--api-url", help="Backend origin (or INCIDENTFORCE_API_URL).", show_default=False)] = None,
    timeout: Annotated[float | None, typer.Option("--timeout", min=0.01, max=300, help="Request timeout in seconds (or INCIDENTFORCE_TIMEOUT).", show_default=False)] = None,
    version: Annotated[bool, typer.Option("--version", callback=_version_option, is_eager=True, help="Show CLI version.")] = False,
) -> None:
    del version
    try:
        ctx.obj = CLIContext(ClientConfig.from_env(api_url=api_url, timeout=timeout), json_output)
    except ConfigurationError as exc:
        typer.echo(f"Configuration error: {exc}", err=True)
        raise typer.Exit(code=2) from None


T = TypeVar("T")
ClientCall = Callable[[IncidentForceClient], T]
client_factory: Callable[[ClientConfig], IncidentForceClient] = IncidentForceClient


def _run(ctx: typer.Context, call: ClientCall[T]) -> None:
    state: CLIContext = ctx.ensure_object(CLIContext)
    try:
        with client_factory(state.config) as client:
            result = call(client)
    except (ApiError, ClientInputError) as exc:
        if state.json_output:
            emit({"error": {"code": exc.code if isinstance(exc, ApiError) else "invalid_argument", "message": str(exc)}}, as_json=True)
        else:
            typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from None
    emit(result, as_json=state.json_output)


@app.command()
def health(ctx: typer.Context) -> None:
    """Check backend availability and database/graph status."""
    _run(ctx, lambda client: client.health())


@incidents_app.command("list")
def incidents_list(
    ctx: typer.Context,
    skip: Annotated[int, typer.Option(min=0, max=1_000_000, help="Number of records to skip.")] = 0,
    limit: Annotated[int, typer.Option(min=1, max=100, help="Maximum records (backend maximum: 100).")]=50,
    status: Annotated[str | None, typer.Option(help="Filter by incident status.")] = None,
    severity: Annotated[str | None, typer.Option(help="Filter by severity.")] = None,
    service_id: Annotated[str | None, typer.Option("--service-id", help="Filter by service ID.")] = None,
) -> None:
    """List incidents with the filters supported by the backend."""
    _run(ctx, lambda client: client.list_incidents(skip=skip, limit=limit, status=status, severity=severity, service_id=service_id))


@incidents_app.command("get")
def incident_get(ctx: typer.Context, incident_id: CLIIdentifier) -> None:
    """Get one incident by its backend ID."""
    _run(ctx, lambda client: client.get_incident(incident_id))


@incidents_app.command("events")
def incident_events(ctx: typer.Context, incident_id: CLIIdentifier) -> None:
    """List the event timeline for an incident."""
    _run(ctx, lambda client: client.get_incident_events(incident_id))


@sessions_app.command("list")
def sessions_list(
    ctx: typer.Context,
    skip: Annotated[int, typer.Option(min=0, max=1_000_000)] = 0,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 50,
    status: Annotated[str | None, typer.Option(help="Filter by session status.")] = None,
    agent_type: Annotated[str | None, typer.Option("--agent-type", help="Filter by agent type.")] = None,
    incident_id: Annotated[str | None, typer.Option("--incident-id", help="Filter by incident ID.")] = None,
) -> None:
    """List sessions using the backend's filters and pagination."""
    _run(ctx, lambda client: client.list_sessions(skip=skip, limit=limit, status=status, agent_type=agent_type, incident_id=incident_id))


@sessions_app.command("get")
def session_get(ctx: typer.Context, session_id: CLIIdentifier) -> None:
    """Get one agent session by its backend ID."""
    _run(ctx, lambda client: client.get_session(session_id))


@sessions_app.command("logs")
def session_logs(
    ctx: typer.Context,
    session_id: CLIIdentifier,
    skip: Annotated[int, typer.Option(min=0, max=1_000_000)] = 0,
    limit: Annotated[int, typer.Option(min=1, max=500, help="Backend maximum: 500.")] = 100,
) -> None:
    """List a bounded page of session logs."""
    _run(ctx, lambda client: client.get_session_logs(session_id, skip=skip, limit=limit))


@sessions_app.command("report")
def session_report(ctx: typer.Context, session_id: CLIIdentifier) -> None:
    """Get the backend-generated session report."""
    _run(ctx, lambda client: client.get_session_report(session_id))


@websites_app.command("list")
def websites_list(
    ctx: typer.Context,
    skip: Annotated[int, typer.Option(min=0, max=1_000_000)] = 0,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 50,
    enabled: Annotated[bool | None, typer.Option("--enabled/--disabled", help="Filter by monitoring state.")] = None,
) -> None:
    """List registered websites, optionally filtered by enabled state."""
    _run(ctx, lambda client: client.list_websites(skip=skip, limit=limit, enabled=enabled))


@websites_app.command("get")
def website_get(ctx: typer.Context, website_id: CLIIdentifier) -> None:
    """Get one website monitor by its backend ID."""
    _run(ctx, lambda client: client.get_website(website_id))


@websites_app.command("checks")
def website_checks(
    ctx: typer.Context,
    website_id: CLIIdentifier,
    skip: Annotated[int, typer.Option(min=0, max=1_000_000)] = 0,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 50,
) -> None:
    """List a page of stored website check results (does not trigger a check)."""
    _run(ctx, lambda client: client.get_website_checks(website_id, skip=skip, limit=limit))


@capabilities_app.command("list")
def capabilities_list(
    ctx: typer.Context,
    agent_type: Annotated[str | None, typer.Option("--agent-type", help="Filter by agent type.")] = None,
    enabled_only: Annotated[bool, typer.Option("--enabled-only/--all")] = False,
) -> None:
    """List capability registry entries."""
    _run(ctx, lambda client: client.list_capabilities(agent_type=agent_type, enabled_only=enabled_only))


@capabilities_app.command("get")
def capability_get(ctx: typer.Context, capability_id: CLIIdentifier) -> None:
    """Get a capability registry entry by ID."""
    _run(ctx, lambda client: client.get_capability(capability_id))


@capabilities_app.command("agent-types")
def agent_types(ctx: typer.Context) -> None:
    """List registered agent types."""
    _run(ctx, lambda client: client.list_agent_types())


@capabilities_app.command("agent-type")
def agent_type_get(ctx: typer.Context, agent_type: CLIIdentifier) -> None:
    """Get one registered agent type by name."""
    _run(ctx, lambda client: client.get_agent_type(agent_type))


@ai_app.command("chat")
def ai_chat(
    ctx: typer.Context,
    message: Annotated[str | None, typer.Option("--message", "-m", callback=_validate_message, help="Question for the advisory AI assistant (1 to 4,000 characters).")]=None,
    incident_id: Annotated[str | None, typer.Option("--incident-id", help="Attach an existing incident's backend context.")] = None,
) -> None:
    """Ask IncidentForce AI for advisory incident-response guidance."""
    if message is None:
        message = typer.prompt("Message")
    _run(ctx, lambda client: client.ai_chat(message or "", incident_id=incident_id))


@ai_app.command("investigate")
def ai_investigate(ctx: typer.Context, incident_id: CLIIdentifier) -> None:
    """Request an advisory, evidence-referenced investigation of an incident."""
    _run(ctx, lambda client: client.investigate_incident(incident_id))


app.add_typer(incidents_app, name="incidents")
app.add_typer(sessions_app, name="sessions")
app.add_typer(websites_app, name="websites")
app.add_typer(capabilities_app, name="capabilities")
app.add_typer(ai_app, name="ai")
