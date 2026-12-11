"""Terminal renderers shared by all CLI commands."""

from __future__ import annotations

import json
from typing import Any

import typer


def emit(value: Any, *, as_json: bool = False) -> None:
    if as_json:
        typer.echo(json.dumps(value, ensure_ascii=False, indent=2, default=str))
        return
    if isinstance(value, dict) and isinstance(value.get("response"), str):
        model = value.get("model", "IncidentForce AI")
        typer.echo(f"IncidentForce AI ({model})\n\n{value['response']}")
        if value.get("context_summary"):
            typer.echo(f"\nContext: {value['context_summary']}")
        return
    if isinstance(value, list):
        if not value:
            typer.echo("No records found.")
            return
        typer.echo(f"{len(value)} record(s)")
        for index, item in enumerate(value, 1):
            typer.echo(f"\n[{index}]")
            _emit_fields(item)
        return
    _emit_fields(value)


def _emit_fields(value: Any, *, indent: int = 0) -> None:
    prefix = " " * indent
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, (dict, list)):
                typer.echo(f"{prefix}{key}:")
                if isinstance(item, list) and not item:
                    typer.echo(f"{prefix}  (none)")
                elif isinstance(item, dict) and not item:
                    typer.echo(f"{prefix}  (none)")
                else:
                    _emit_fields(item, indent=indent + 2)
            else:
                text = str(item).replace("\r", " ").replace("\n", " ")
                if len(text) > 240:
                    text = f"{text[:237]}..."
                typer.echo(f"{prefix}{key}: {text}")
    elif isinstance(value, list):
        for item in value:
            typer.echo(f"{prefix}-")
            _emit_fields(item, indent=indent + 2)
    else:
        typer.echo(f"{prefix}{value}")
