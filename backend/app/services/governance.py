"""Shared transactional audit and in-app notification helpers."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..models import AuditEvent, Notification, TeamMembership


def audit_action(db: Session, *, team_id: str | None, actor_id: str | None, action: str, resource_type: str, resource_id: str | None, outcome: str = "success", metadata: dict | None = None) -> AuditEvent:
    event = AuditEvent(team_id=team_id, actor_id=actor_id, action=action, resource_type=resource_type, resource_id=resource_id, outcome=outcome, safe_metadata=metadata)
    db.add(event)
    return event


def notify_team(db: Session, *, team_id: str | None, kind: str, title: str, body: str, resource_type: str | None = None, resource_id: str | None = None, dedupe_key: str | None = None, exclude_user_id: str | None = None) -> None:
    if not team_id:
        return
    members = db.scalars(select(TeamMembership).where(TeamMembership.team_id == team_id)).all()
    for membership in members:
        if membership.user_id == exclude_user_id:
            continue
        statement = sqlite_insert(Notification).values(
            user_id=membership.user_id,
            team_id=team_id,
            kind=kind,
            title=title,
            body=body,
            resource_type=resource_type,
            resource_id=resource_id,
            dedupe_key=dedupe_key,
        )
        if dedupe_key is not None:
            statement = statement.on_conflict_do_nothing(
                index_elements=[Notification.user_id, Notification.dedupe_key]
            )
        db.execute(statement)
