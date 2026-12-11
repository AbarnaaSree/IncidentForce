"""M9 approval, notification, report and audit APIs."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from .auth import current_user
from .deps import get_db_session
from ..models import ApprovalRequest, AuditEvent, Notification, TeamMembership, User
from ..services.authorization import membership_for, require_permission

router = APIRouter(prefix="/api/v1", tags=["governance"])


def _approval_payload(item: ApprovalRequest) -> dict:
    return {"id": item.id, "team_id": item.team_id, "requester_id": item.requester_id, "reviewer_id": item.reviewer_id, "action": item.action, "resource_type": item.resource_type, "resource_id": item.resource_id, "reason": item.reason, "status": item.status, "review_comments": item.review_comments, "expires_at": item.expires_at, "created_at": item.created_at, "reviewed_at": item.reviewed_at}


def _notification_payload(item: Notification) -> dict:
    return {"id": item.id, "team_id": item.team_id, "kind": item.kind, "title": item.title, "body": item.body, "resource_type": item.resource_type, "resource_id": item.resource_id, "is_read": item.is_read, "created_at": item.created_at}


def _audit_payload(item: AuditEvent) -> dict:
    return {"id": item.id, "team_id": item.team_id, "actor_id": item.actor_id, "action": item.action, "resource_type": item.resource_type, "resource_id": item.resource_id, "outcome": item.outcome, "metadata": item.safe_metadata, "created_at": item.created_at}


class ApprovalCreate(BaseModel):
    action: str = Field(min_length=1, max_length=120)
    resource_type: str = Field(min_length=1, max_length=80)
    resource_id: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=2000)


class ApprovalDecision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    comments: str | None = Field(default=None, max_length=2000)


def _team_id(team_id: str | None, user: User, db: Session) -> str:
    if team_id:
        membership_for(db, user.id, team_id)
        return team_id
    membership = db.scalar(select(TeamMembership).where(TeamMembership.user_id == user.id).order_by(TeamMembership.created_at))
    if not membership:
        raise HTTPException(status_code=403, detail="You do not belong to a team")
    return membership.team_id


def _expire_approvals(db: Session, team_id: str) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows = db.scalars(select(ApprovalRequest).where(ApprovalRequest.team_id == team_id, ApprovalRequest.status == "pending", ApprovalRequest.expires_at.is_not(None), ApprovalRequest.expires_at <= now)).all()
    for item in rows:
        item.status = "expired"
        db.add(AuditEvent(team_id=team_id, actor_id=None, action="approval.expired", resource_type="approval", resource_id=item.id))


@router.post("/teams/{team_id}/approvals", status_code=201)
def create_approval(team_id: str, payload: ApprovalCreate, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "approvals.request")
    from ..models import AgentSession, Incident, Service, Website
    resource_models = {"incident": Incident, "session": AgentSession, "website": Website, "service": Service}
    model = resource_models.get(payload.resource_type)
    target = db.get(model, payload.resource_id) if model else None
    if target is None:
        raise HTTPException(status_code=404, detail="Approval target was not found")
    if payload.resource_type != "service" and target.team_id != team_id:
        raise HTTPException(status_code=404, detail="Approval target was not found")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    item = ApprovalRequest(team_id=team_id, requester_id=user.id, action=payload.action, resource_type=payload.resource_type, resource_id=payload.resource_id, reason=payload.reason, expires_at=now + timedelta(days=7))
    db.add(item)
    db.flush()
    db.add(AuditEvent(team_id=team_id, actor_id=user.id, action="approval.requested", resource_type="approval", resource_id=item.id))
    reviewers = db.scalars(select(TeamMembership).where(TeamMembership.team_id == team_id, TeamMembership.role.in_(["owner", "admin"]), TeamMembership.user_id != user.id)).all()
    for reviewer in reviewers:
        db.add(Notification(user_id=reviewer.user_id, team_id=team_id, kind="approval_requested", title="Approval requested", body=f"{payload.action} requires review", resource_type="approval", resource_id=item.id, dedupe_key=f"approval:{item.id}"))
    db.commit()
    return _approval_payload(item)


@router.get("/teams/{team_id}/approvals")
def list_approvals(team_id: str, status: str | None = Query(default=None, pattern="^(pending|approved|rejected|expired|cancelled)$"), limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    membership_for(db, user.id, team_id)
    _expire_approvals(db, team_id)
    db.commit()
    query = select(ApprovalRequest).where(ApprovalRequest.team_id == team_id)
    if status:
        query = query.where(ApprovalRequest.status == status)
    return [_approval_payload(item) for item in db.scalars(query.order_by(ApprovalRequest.created_at.desc()).offset(offset).limit(limit)).all()]


@router.post("/teams/{team_id}/approvals/{approval_id}/decision")
def decide_approval(team_id: str, approval_id: str, payload: ApprovalDecision, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "approvals.review")
    item = db.scalar(select(ApprovalRequest).where(ApprovalRequest.id == approval_id, ApprovalRequest.team_id == team_id).with_for_update())
    if not item:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if item.requester_id == user.id:
        raise HTTPException(status_code=403, detail="You cannot review your own approval request")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    updated = db.execute(
        update(ApprovalRequest)
        .where(ApprovalRequest.id == approval_id, ApprovalRequest.team_id == team_id, ApprovalRequest.status == "pending", or_(ApprovalRequest.expires_at.is_(None), ApprovalRequest.expires_at > now))
        .values(status=payload.decision, reviewer_id=user.id, review_comments=payload.comments, reviewed_at=now)
    )
    if updated.rowcount != 1:
        db.rollback()
        current = db.scalar(select(ApprovalRequest).where(ApprovalRequest.id == approval_id, ApprovalRequest.team_id == team_id))
        if current and current.status == "pending" and current.expires_at and current.expires_at <= now:
            raise HTTPException(status_code=409, detail="Approval request has expired")
        raise HTTPException(status_code=409, detail="Approval request has already been decided")
    item.status = payload.decision
    item.reviewer_id = user.id
    item.review_comments = payload.comments
    item.reviewed_at = now
    db.add(AuditEvent(team_id=team_id, actor_id=user.id, action=f"approval.{payload.decision}", resource_type="approval", resource_id=item.id))
    db.add(Notification(user_id=item.requester_id, team_id=team_id, kind=f"approval_{payload.decision}", title=f"Approval {payload.decision}", body=f"Your request for {item.action} was {payload.decision}", resource_type="approval", resource_id=item.id, dedupe_key=f"decision:{item.id}"))
    db.commit()
    return _approval_payload(item)


@router.get("/notifications")
def list_notifications(team_id: str | None = None, unread_only: bool = False, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    # Keep team membership in the query itself so paging and every access path
    # only operate on notifications whose team the user currently belongs to.
    visible_teams = select(TeamMembership.team_id).where(TeamMembership.user_id == user.id)
    query = select(Notification).where(
        Notification.user_id == user.id,
        or_(Notification.team_id.is_(None), Notification.team_id.in_(visible_teams)),
    )
    if team_id:
        membership_for(db, user.id, team_id)
        query = query.where(Notification.team_id == team_id)
    if unread_only:
        query = query.where(Notification.is_read.is_(False))
    return [_notification_payload(item) for item in db.scalars(query.order_by(Notification.created_at.desc()).offset(offset).limit(limit)).all()]


@router.post("/notifications/{notification_id}/read", status_code=204)
def mark_notification_read(notification_id: str, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    visible_teams = select(TeamMembership.team_id).where(TeamMembership.user_id == user.id)
    item = db.scalar(select(Notification).where(
        Notification.id == notification_id,
        Notification.user_id == user.id,
        or_(Notification.team_id.is_(None), Notification.team_id.in_(visible_teams)),
    ))
    if not item:
        # Use the same response for missing and inaccessible IDs.
        raise HTTPException(status_code=404, detail="Notification not found")
    item.is_read = True
    db.commit()
    return None


@router.post("/notifications/read-all", status_code=204)
def mark_all_read(team_id: str | None = None, user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    visible_teams = select(TeamMembership.team_id).where(TeamMembership.user_id == user.id)
    query = select(Notification).where(
        Notification.user_id == user.id,
        Notification.is_read.is_(False),
        or_(Notification.team_id.is_(None), Notification.team_id.in_(visible_teams)),
    )
    if team_id:
        membership_for(db, user.id, team_id)
        query = query.where(Notification.team_id == team_id)
    for item in db.scalars(query):
        item.is_read = True
    db.commit()
    return None


@router.get("/teams/{team_id}/audit")
def audit_events(team_id: str, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "audit.read")
    return [_audit_payload(item) for item in db.scalars(select(AuditEvent).where(AuditEvent.team_id == team_id).order_by(AuditEvent.created_at.desc()).offset(offset).limit(limit)).all()]


@router.get("/teams/{team_id}/reports/operations")
def operations_report(team_id: str, start: datetime | None = None, end: datetime | None = None, export: str = Query("json", pattern="^(json|csv)$"), user: User = Depends(current_user), db: Session = Depends(get_db_session)):
    require_permission(db, user.id, team_id, "reports.read")
    from ..models import AgentSession, ApprovalRequest, Incident, Website, WebsiteCheck
    if start and end and start > end:
        raise HTTPException(status_code=422, detail="start must be before end")
    incidents = select(Incident).where(Incident.team_id == team_id)
    sessions = select(AgentSession).where(AgentSession.team_id == team_id)
    if start:
        incidents = incidents.where(Incident.created_at >= start)
        sessions = sessions.where(AgentSession.created_at >= start)
    if end:
        incidents = incidents.where(Incident.created_at <= end)
        sessions = sessions.where(AgentSession.created_at <= end)
    incident_rows = db.scalars(incidents).all()
    session_rows = db.scalars(sessions).all()
    websites_query = select(Website).where(Website.team_id == team_id)
    checks_query = select(WebsiteCheck).join(Website, Website.id == WebsiteCheck.website_id).where(Website.team_id == team_id)
    approvals_query = select(ApprovalRequest).where(ApprovalRequest.team_id == team_id)
    if start:
        checks_query = checks_query.where(WebsiteCheck.checked_at >= start)
        approvals_query = approvals_query.where(ApprovalRequest.created_at >= start)
    if end:
        checks_query = checks_query.where(WebsiteCheck.checked_at <= end)
        approvals_query = approvals_query.where(ApprovalRequest.created_at <= end)
    website_rows = db.scalars(websites_query).all()
    check_rows = db.scalars(checks_query).all()
    approval_rows = db.scalars(approvals_query).all()
    result = {"team_id": team_id, "start": start, "end": end, "incidents": {"total": len(incident_rows), "by_status": {}, "by_severity": {}}, "sessions": {"total": len(session_rows), "by_status": {}, "by_agent_type": {}}, "websites": {"total": len(website_rows), "checks": len(check_rows), "available_checks": sum(1 for row in check_rows if row.available)}, "approvals": {"total": len(approval_rows), "by_status": {}}}
    for row in incident_rows:
        result["incidents"]["by_status"][row.status] = result["incidents"]["by_status"].get(row.status, 0) + 1
        result["incidents"]["by_severity"][row.severity] = result["incidents"]["by_severity"].get(row.severity, 0) + 1
    for row in session_rows:
        result["sessions"]["by_status"][row.status] = result["sessions"]["by_status"].get(row.status, 0) + 1
        result["sessions"]["by_agent_type"][row.agent_type] = result["sessions"]["by_agent_type"].get(row.agent_type, 0) + 1
    for row in approval_rows:
        result["approvals"]["by_status"][row.status] = result["approvals"]["by_status"].get(row.status, 0) + 1
    from ..services.governance import audit_action
    audit_action(db, team_id=team_id, actor_id=user.id, action="report.generated", resource_type="report", resource_id=None, metadata={"report_type": "operations", "export": export})
    db.commit()
    if export == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(["category", "key", "count"])
        writer.writerow(["incidents", "total", result["incidents"]["total"]])
        writer.writerow(["sessions", "total", result["sessions"]["total"]])
        writer.writerow(["websites", "total", result["websites"]["total"]])
        writer.writerow(["website_checks", "total", result["websites"]["checks"]])
        writer.writerow(["website_checks", "available", result["websites"]["available_checks"]])
        writer.writerow(["approvals", "total", result["approvals"]["total"]])
        for key, value in result["incidents"]["by_status"].items(): writer.writerow(["incident_status", key, value])
        for key, value in result["incidents"]["by_severity"].items(): writer.writerow(["incident_severity", key, value])
        for key, value in result["sessions"]["by_status"].items(): writer.writerow(["session_status", key, value])
        for key, value in result["approvals"]["by_status"].items(): writer.writerow(["approval_status", key, value])
        return Response(stream.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=incidentforce-report.csv"})
    return result
