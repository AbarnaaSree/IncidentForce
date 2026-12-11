"""Website monitoring API routes for IncidentForce M5.

Endpoints:
- POST   /api/v1/websites          - Register a website
- GET    /api/v1/websites          - List registered websites
- GET    /api/v1/websites/{id}     - Retrieve website details
- PATCH  /api/v1/websites/{id}     - Update website configuration
- DELETE /api/v1/websites/{id}     - Delete a website (cascades check history)
- POST   /api/v1/websites/{id}/check - Run a manual health check
- GET    /api/v1/websites/{id}/checks - Check history
- GET    /api/v1/websites/{id}/status - Current website status
"""

from __future__ import annotations

from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, desc
from sqlalchemy.orm import Session

from .deps import get_db_session
from ..models import AuditEvent, Website, WebsiteCheck
from ..schemas import (
    CheckResultRead,
    ErrorResponse,
    WebsiteCheckRead,
    WebsiteCreate,
    WebsiteRead,
    WebsiteUpdate,
)
from ..services.website_monitor_service import run_health_check, validate_url
from ..services.website_monitor_scheduler import scheduler as monitor_scheduler

router = APIRouter(prefix="/websites", tags=["websites"])


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #

def _get_website_or_404(db: Session, website_id: str) -> Website:
    website = db.get(Website, website_id)
    if website is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorResponse(
                detail=f"Website {website_id} not found",
                code="not_found",
            ).model_dump(),
        )
    return website


def _website_to_read(website: Website) -> WebsiteRead:
    return WebsiteRead.model_validate(website)


# --------------------------------------------------------------------------- #
# Routes                                                                      #
# --------------------------------------------------------------------------- #


@router.post(
    "",
    response_model=WebsiteRead,
    responses={400: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def create_website(
    response: Response,
    website_data: WebsiteCreate,
    db: Session = Depends(get_db_session),
) -> WebsiteRead:
    """Register a website for monitoring.

    The URL is validated for SSRF safety before the website is persisted:
    only HTTP/HTTPS, no credentials, valid port, and every resolved DNS
    address must be globally routable.
    """
    # Validate the destination before persisting (rejects unsafe targets).
    try:
        validate_url(website_data.url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=ErrorResponse(detail=str(exc), code="invalid_url").model_dump(),
        )

    # Enforce unique name.
    existing = db.execute(
        select(Website).where(Website.name == website_data.name)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=ErrorResponse(
                detail=f"Website name '{website_data.name}' already exists",
                code="duplicate_name",
            ).model_dump(),
        )

    website = Website(
        name=website_data.name,
        url=website_data.url,
        description=website_data.description,
        enabled=website_data.enabled,
        interval_seconds=website_data.interval_seconds,
        timeout_seconds=website_data.timeout_seconds,
        expected_status_codes=website_data.expected_status_codes,
        expected_content=website_data.expected_content,
    )
    db.add(website)
    db.flush()
    db.add(AuditEvent(team_id=website.team_id, actor_id=db.info.get("actor_id"), action="website.created", resource_type="website", resource_id=website.id))
    db.commit()
    db.refresh(website)
    response.status_code = status.HTTP_201_CREATED
    return _website_to_read(website)


@router.get("", response_model=List[WebsiteRead])
def list_websites(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    enabled: Optional[bool] = Query(None, description="Filter by enabled flag"),
    db: Session = Depends(get_db_session),
) -> List[WebsiteRead]:
    """List registered websites."""
    stmt = select(Website).order_by(Website.created_at.desc())
    if enabled is not None:
        stmt = stmt.where(Website.enabled == enabled)
    stmt = stmt.offset(skip).limit(limit)
    websites = db.execute(stmt).scalars().all()
    return [_website_to_read(w) for w in websites]


@router.get(
    "/{website_id}",
    response_model=WebsiteRead,
    responses={404: {"model": ErrorResponse}},
)
def get_website(
    website_id: str,
    db: Session = Depends(get_db_session),
) -> WebsiteRead:
    """Retrieve a single website by ID."""
    return _website_to_read(_get_website_or_404(db, website_id))


@router.patch(
    "/{website_id}",
    response_model=WebsiteRead,
    responses={
        404: {"model": ErrorResponse},
        400: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
    },
)
def update_website(
    website_id: str,
    update: WebsiteUpdate,
    db: Session = Depends(get_db_session),
) -> WebsiteRead:
    """Update website configuration.

    Re-validates the URL if it changed so unsafe destinations cannot be
    introduced via an update.
    """
    website = _get_website_or_404(db, website_id)

    if update.name is not None and update.name != website.name:
        existing = db.execute(
            select(Website).where(Website.name == update.name)
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=ErrorResponse(
                    detail=f"Website name '{update.name}' already exists",
                    code="duplicate_name",
                ).model_dump(),
            )
        website.name = update.name

    if update.url is not None and update.url != website.url:
        try:
            validate_url(update.url)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=ErrorResponse(detail=str(exc), code="invalid_url").model_dump(),
            )
        website.url = update.url

    if update.description is not None:
        website.description = update.description
    if update.enabled is not None:
        website.enabled = update.enabled
    if update.interval_seconds is not None:
        website.interval_seconds = update.interval_seconds
    if update.timeout_seconds is not None:
        website.timeout_seconds = update.timeout_seconds
    if update.expected_status_codes is not None:
        website.expected_status_codes = update.expected_status_codes
    if update.expected_content is not None:
        website.expected_content = update.expected_content

    db.add(AuditEvent(team_id=website.team_id, actor_id=db.info.get("actor_id"), action="website.updated", resource_type="website", resource_id=website.id, safe_metadata={"fields": sorted(update.model_dump(exclude_unset=True).keys())}))
    db.commit()
    db.refresh(website)
    return _website_to_read(website)


@router.delete(
    "/{website_id}",
    responses={404: {"model": ErrorResponse}},
)
def delete_website(
    website_id: str,
    db: Session = Depends(get_db_session),
) -> dict[str, str]:
    """Delete a website.

    Check history is cascade-deleted via the ORM relationship
    (``cascade="all, delete-orphan"``).
    """
    website = _get_website_or_404(db, website_id)
    db.add(AuditEvent(team_id=website.team_id, actor_id=db.info.get("actor_id"), action="website.deleted", resource_type="website", resource_id=website.id))
    db.delete(website)
    db.commit()
    return {"status": "deleted", "id": website_id}


@router.post(
    "/{website_id}/check",
    response_model=CheckResultRead,
    responses={404: {"model": ErrorResponse}},
)
def check_website_endpoint(
    website_id: str,
    db: Session = Depends(get_db_session),
) -> CheckResultRead:
    """Run an on-demand health check for a website.

    The request database session is closed before the network request.
    The service uses a fresh session to persist the check result.
    """
    website = _get_website_or_404(db, website_id)

    # Capture the ID while the request session is active.
    website_id = website.id
    db.add(AuditEvent(team_id=website.team_id, actor_id=db.info.get("actor_id"), action="website.manual_check_requested", resource_type="website", resource_id=website_id))
    db.commit()
    db.refresh(website)

    # Close the request session before performing network activity.
    db.close()

    # Performs the HTTP request and persists the result using a fresh session.
    try:
        result = monitor_scheduler.run_manual_check(
            website,
            check_fn=run_health_check,
        )
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return CheckResultRead(
        available=result.available,
        status_code=result.status_code,
        response_time_ms=result.response_time_ms,
        error_category=result.error_category,
        error_message=result.error_message,
    )


@router.get(
    "/{website_id}/checks",
    response_model=List[WebsiteCheckRead],
    responses={404: {"model": ErrorResponse}},
)
def list_checks(
    website_id: str,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db_session),
) -> List[WebsiteCheckRead]:
    """Return check history for a website, most recent first."""
    _get_website_or_404(db, website_id)
    stmt = (
        select(WebsiteCheck)
        .where(WebsiteCheck.website_id == website_id)
        .order_by(desc(WebsiteCheck.checked_at))
        .offset(skip)
        .limit(limit)
    )
    checks = db.execute(stmt).scalars().all()
    return [WebsiteCheckRead.model_validate(c) for c in checks]


@router.get(
    "/{website_id}/status",
    responses={404: {"model": ErrorResponse}},
)
def get_status(
    website_id: str,
    db: Session = Depends(get_db_session),
) -> dict[str, Any]:
    """Return the current monitoring status of a website."""
    website = _get_website_or_404(db, website_id)
    return {
        "id": website.id,
        "name": website.name,
        "url": website.url,
        "enabled": website.enabled,
        "status": website.status,
        "last_check_at": website.last_check_at,
        "last_success_at": website.last_success_at,
    }
