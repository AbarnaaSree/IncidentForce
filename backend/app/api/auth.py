"""Authentication and team management API for M9."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import hashlib
import os
import secrets

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .deps import get_db_session
from ..models import AgentSession, AuditEvent, Incident, RevokedToken, Team, TeamInvitation, TeamMembership, User, Website
from ..services.auth import DUMMY_PASSWORD_HASH, AuthConfigurationError, decode_token, hash_password, issue_token, verify_password
from ..services.authorization import membership_for, require_permission
from ..services import team_scope  # noqa: F401 — installs SQLAlchemy team scoping hooks

router = APIRouter(tags=["authentication", "teams"])
bearer = HTTPBearer(auto_error=False)


class RegisterRequest(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=256)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class TeamCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class TeamUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class MemberAdd(BaseModel):
    email: EmailStr
    role: str = Field(pattern="^(admin|operator|viewer)$")


class RoleUpdate(BaseModel):
    role: str = Field(pattern="^(admin|operator|viewer)$")


class InvitationCreate(BaseModel):
    email: EmailStr
    role: str = Field(pattern="^(admin|operator|viewer)$")


class InvitationAccept(BaseModel):
    token: str = Field(min_length=32, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=256)


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), x_incidentforce_team: str | None = Header(default=None), db: Session = Depends(get_db_session)) -> User:
    if not credentials:
        raise HTTPException(status_code=401, detail="Authentication required", headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = decode_token(credentials.credentials)
    except AuthConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired access token", headers={"WWW-Authenticate": "Bearer"}) from None
    if db.get(RevokedToken, claims["jti"]):
        raise HTTPException(status_code=401, detail="Invalid or expired access token", headers={"WWW-Authenticate": "Bearer"})
    user = db.get(User, claims["sub"])
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or expired access token", headers={"WWW-Authenticate": "Bearer"})
    memberships = db.scalars(select(TeamMembership).where(TeamMembership.user_id == user.id)).all()
    if not memberships:
        raise HTTPException(status_code=403, detail="User does not belong to a team")
    selected = next((row for row in memberships if row.team_id == x_incidentforce_team), None) if x_incidentforce_team else memberships[0]
    if not selected:
        raise HTTPException(status_code=403, detail="You do not have access to the selected team")
    db.info["team_id"] = selected.team_id
    db.info["actor_id"] = user.id
    return user


def require_operational_write(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db_session)) -> None:
    """Require operator-level access for existing operational mutations."""
    path = request.url.path
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return
    if path.startswith("/api/v1/ai/") or path.startswith("/api/v1/capabilities/"):
        return
    team_id = db.info.get("team_id")
    if not team_id:
        raise HTTPException(status_code=403, detail="Team context is required")
    require_permission(db, user.id, team_id, "resources.write")


@router.post("/api/v1/auth/register", status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db_session)):
    """Bootstrap the first owner account. Subsequent accounts require team invitation."""
    try:
        # Serialize the one-time bootstrap check under SQLite's write lock.
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        key = os.getenv("INCIDENTFORCE_SECRET_KEY", "")
        if len(key.strip()) < 32:
            raise AuthConfigurationError("Authentication is unavailable: configure INCIDENTFORCE_SECRET_KEY with at least 32 characters.")
        if db.scalar(select(func.count(User.id))) > 0:
            raise HTTPException(status_code=403, detail="Open registration is disabled; ask a team owner to add your account")
        user = User(email=payload.email.lower(), display_name=payload.display_name, password_hash=hash_password(payload.password))
        db.add(user)
        db.flush()
        team = Team(name="IncidentForce Team", created_by=user.id)
        db.add(team)
        db.flush()
        db.add(TeamMembership(team_id=team.id, user_id=user.id, role="owner"))
        # Preserve access to pre-M9 operational records by assigning legacy rows
        # to the first workspace. New writes are scoped by the selected team.
        for model in (Incident, AgentSession, Website):
            db.execute(update(model).where(model.team_id.is_(None)).values(team_id=team.id))
        db.add(AuditEvent(team_id=team.id, actor_id=user.id, action="auth.bootstrap", resource_type="user", resource_id=user.id))
        token, _, expiry = issue_token(user.id)
        db.commit()
        return {"access_token": token, "token_type": "bearer", "expires_at": expiry.isoformat(), "user": {"id": user.id, "email": user.email, "display_name": user.display_name}, "team_id": team.id}
    except AuthConfigurationError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail=str(exc)) from None


@router.post("/api/v1/auth/accept-invitation", status_code=201)
def accept_invitation(payload: InvitationAccept, db: Session = Depends(get_db_session)):
    # SQLite does not implement SELECT FOR UPDATE; reserve the write transaction
    # before checking and consuming the one-time invitation.
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    digest = hashlib.sha256(payload.token.encode()).hexdigest()
    invite = db.scalar(select(TeamInvitation).where(TeamInvitation.token_hash == digest).with_for_update())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not invite or invite.accepted_at or invite.expires_at <= now:
        raise HTTPException(status_code=400, detail="Invitation is invalid or expired")
    user = db.scalar(select(User).where(User.email == invite.email))
    if user:
        raise HTTPException(status_code=409, detail="An account already exists for this invitation email")
    user = User(email=invite.email, display_name=payload.display_name, password_hash=hash_password(payload.password))
    db.add(user)
    db.flush()
    db.add(TeamMembership(team_id=invite.team_id, user_id=user.id, role=invite.role))
    invite.accepted_at = now
    db.add(AuditEvent(team_id=invite.team_id, actor_id=user.id, action="team.invitation_accepted", resource_type="user", resource_id=user.id))
    from ..services.governance import notify_team
    notify_team(db, team_id=invite.team_id, kind="team_member_added", title="New team member", body=f"{user.display_name} joined the team", resource_type="user", resource_id=user.id, dedupe_key=f"membership:{invite.team_id}:{user.id}", exclude_user_id=user.id)
    db.commit()
    return {"user_id": user.id, "team_id": invite.team_id, "role": invite.role}


@router.post("/api/v1/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db_session)):
    try:
        # Deliberately return the same response for unknown email and bad password.
        user = db.scalar(select(User).where(User.email == payload.email.lower()))
        candidate_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        password_valid = verify_password(payload.password, candidate_hash)
        if not user or not user.is_active or not password_valid:
            db.add(AuditEvent(team_id=None, actor_id=None, action="auth.login_failed", resource_type="user", outcome="failed"))
            db.commit()
            raise HTTPException(status_code=401, detail="Invalid email or password")
        token, _, expiry = issue_token(user.id)
        membership = db.scalar(select(TeamMembership).where(TeamMembership.user_id == user.id))
        db.add(AuditEvent(team_id=membership.team_id if membership else None, actor_id=user.id, action="auth.login_succeeded", resource_type="user", resource_id=user.id))
        db.commit()
        return {"access_token": token, "token_type": "bearer", "expires_at": expiry.isoformat(), "user": {"id": user.id, "email": user.email, "display_name": user.display_name}}
    except AuthConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@router.get("/api/v1/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    teams = db.scalars(select(TeamMembership).where(TeamMembership.user_id == user.id)).all()
    return {"id": user.id, "email": user.email, "display_name": user.display_name, "teams": [{"id": m.team_id, "role": m.role} for m in teams]}


@router.post("/api/v1/auth/logout", status_code=204)
def logout(credentials: HTTPAuthorizationCredentials = Depends(bearer), user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    claims = decode_token(credentials.credentials)
    db.add(RevokedToken(jti=claims["jti"], expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc).replace(tzinfo=None)))
    db.add(AuditEvent(team_id=db.info.get("team_id"), actor_id=user.id, action="auth.logout", resource_type="user", resource_id=user.id))
    db.commit()
    return None


@router.get("/api/v1/teams")
def list_teams(user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    memberships = db.scalars(select(TeamMembership).where(TeamMembership.user_id == user.id)).all()
    return [{"id": m.team_id, "name": db.get(Team, m.team_id).name, "role": m.role} for m in memberships]


@router.post("/api/v1/teams", status_code=201)
def create_team(payload: TeamCreate, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    team = Team(name=payload.name, created_by=user.id)
    db.add(team)
    db.flush()
    db.add(TeamMembership(team_id=team.id, user_id=user.id, role="owner"))
    db.add(AuditEvent(team_id=team.id, actor_id=user.id, action="team.created", resource_type="team", resource_id=team.id))
    db.commit()
    return {"id": team.id, "name": team.name, "role": "owner"}


@router.get("/api/v1/teams/{team_id}")
def get_team(team_id: str, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    membership_for(db, user.id, team_id)
    team = db.get(Team, team_id)
    return {"id": team.id, "name": team.name, "created_at": team.created_at}


@router.patch("/api/v1/teams/{team_id}")
def update_team(team_id: str, payload: TeamUpdate, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "team.manage")
    team = db.get(Team, team_id)
    team.name = payload.name
    db.add(AuditEvent(team_id=team_id, actor_id=user.id, action="team.updated", resource_type="team", resource_id=team_id))
    db.commit()
    return {"id": team.id, "name": team.name}


@router.post("/api/v1/teams/{team_id}/transfer-ownership/{member_id}")
def transfer_ownership(team_id: str, member_id: str, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    owner = require_permission(db, user.id, team_id, "team.manage")
    if owner.role != "owner":
        raise HTTPException(status_code=403, detail="Only the current owner can transfer ownership")
    target = db.scalar(select(TeamMembership).where(TeamMembership.team_id == team_id, TeamMembership.user_id == member_id))
    if not target:
        raise HTTPException(status_code=404, detail="Team member not found")
    owner.role, target.role = target.role, "owner"
    db.add(AuditEvent(team_id=team_id, actor_id=user.id, action="team.ownership_transferred", resource_type="team", resource_id=team_id, safe_metadata={"new_owner_id": member_id}))
    db.commit()
    return {"team_id": team_id, "owner_id": member_id}


@router.post("/api/v1/teams/{team_id}/invitations", status_code=201)
def create_invitation(team_id: str, payload: InvitationCreate, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "members.manage")
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    invitation = TeamInvitation(team_id=team_id, email=payload.email.lower(), role=payload.role, token_hash=hashlib.sha256(token.encode()).hexdigest(), expires_at=now + timedelta(days=7), created_by=user.id)
    db.add(invitation)
    db.add(AuditEvent(team_id=team_id, actor_id=user.id, action="team.invitation_created", resource_type="invitation", resource_id=invitation.id))
    db.commit()
    # No email delivery is implemented. The one-time secret is returned only to
    # the authorized inviter for manual out-of-band delivery.
    return {"id": invitation.id, "email": invitation.email, "role": invitation.role, "expires_at": invitation.expires_at, "invitation_token": token}


@router.get("/api/v1/teams/{team_id}/members")
def list_members(team_id: str, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    membership_for(db, user.id, team_id)
    rows = db.scalars(select(TeamMembership).where(TeamMembership.team_id == team_id)).all()
    return [{"user_id": m.user_id, "email": db.get(User, m.user_id).email, "display_name": db.get(User, m.user_id).display_name, "role": m.role} for m in rows]


@router.post("/api/v1/teams/{team_id}/members", status_code=201)
def add_member(team_id: str, payload: MemberAdd, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "members.manage")
    target = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not target:
        raise HTTPException(status_code=404, detail="Create the user account before adding them")
    if db.scalar(select(TeamMembership).where(TeamMembership.team_id == team_id, TeamMembership.user_id == target.id)):
        raise HTTPException(status_code=409, detail="User is already a team member")
    membership = TeamMembership(team_id=team_id, user_id=target.id, role=payload.role)
    db.add(membership)
    db.add(AuditEvent(team_id=team_id, actor_id=user.id, action="team.member_added", resource_type="user", resource_id=target.id))
    from ..services.governance import notify_team
    notify_team(db, team_id=team_id, kind="team_member_added", title="Team member added", body=f"{target.display_name} joined the team", resource_type="user", resource_id=target.id, dedupe_key=f"membership:{team_id}:{target.id}", exclude_user_id=target.id)
    db.commit()
    return {"user_id": target.id, "role": membership.role}


@router.patch("/api/v1/teams/{team_id}/members/{member_id}")
def update_member(team_id: str, member_id: str, payload: RoleUpdate, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "members.manage")
    membership = db.scalar(select(TeamMembership).where(TeamMembership.team_id == team_id, TeamMembership.user_id == member_id))
    if not membership:
        raise HTTPException(status_code=404, detail="Team member not found")
    if membership.role == "owner":
        raise HTTPException(status_code=409, detail="Transfer ownership before changing the owner role")
    if membership.role == payload.role:
        return {"user_id": member_id, "role": membership.role}
    membership.role = payload.role
    db.add(AuditEvent(team_id=team_id, actor_id=user.id, action="team.role_changed", resource_type="user", resource_id=member_id, safe_metadata={"role": payload.role}))
    from ..services.governance import notify_team
    notify_team(db, team_id=team_id, kind="team_role_changed", title="Team role changed", body=f"A member's role was updated to {payload.role}", resource_type="user", resource_id=member_id, dedupe_key=f"role:{team_id}:{member_id}:{payload.role}", exclude_user_id=member_id)
    db.commit()
    return {"user_id": member_id, "role": membership.role}


@router.delete("/api/v1/teams/{team_id}/members/{member_id}", status_code=204)
def remove_member(team_id: str, member_id: str, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "members.manage")
    membership = db.scalar(select(TeamMembership).where(TeamMembership.team_id == team_id, TeamMembership.user_id == member_id))
    if not membership:
        raise HTTPException(status_code=404, detail="Team member not found")
    if membership.role == "owner":
        raise HTTPException(status_code=409, detail="Transfer ownership before removing the owner")
    db.add(AuditEvent(team_id=team_id, actor_id=user.id, action="team.member_removed", resource_type="user", resource_id=member_id))
    from ..services.governance import notify_team
    notify_team(db, team_id=team_id, kind="team_member_removed", title="Team member removed", body="A member was removed from the team", resource_type="user", resource_id=member_id, exclude_user_id=member_id)
    db.delete(membership)
    db.commit()
    return None
