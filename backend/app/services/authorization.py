"""Centralized M9 role permissions and team membership checks."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import TeamMembership

ROLE_PERMISSIONS = {
    "owner": {"team.manage", "members.manage", "resources.write", "approvals.request", "approvals.review", "reports.read", "audit.read"},
    "admin": {"members.manage", "resources.write", "approvals.request", "approvals.review", "reports.read", "audit.read"},
    "operator": {"resources.write", "approvals.request", "reports.read"},
    "viewer": {"reports.read"},
}


def membership_for(db: Session, user_id: str, team_id: str) -> TeamMembership:
    membership = db.scalar(select(TeamMembership).where(TeamMembership.user_id == user_id, TeamMembership.team_id == team_id))
    if membership is None:
        raise HTTPException(status_code=403, detail="You do not have access to this team")
    return membership


def require_permission(db: Session, user_id: str, team_id: str, permission: str) -> TeamMembership:
    membership = membership_for(db, user_id, team_id)
    if permission not in ROLE_PERMISSIONS.get(membership.role, set()):
        raise HTTPException(status_code=403, detail="Insufficient team permissions")
    return membership
