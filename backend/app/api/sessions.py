"""Session API routes for IncidentForce M3.

Endpoints:
- POST   /api/v1/sessions          - Create a session
- GET    /api/v1/sessions          - List sessions (with pagination/filtering)
- GET    /api/v1/sessions/{id}     - Retrieve one session
- POST   /api/v1/sessions/{id}/start - Start session
- POST   /api/v1/sessions/{id}/pause - Pause session
- POST   /api/v1/sessions/{id}/resume - Resume session
- POST   /api/v1/sessions/{id}/stop - Stop session
- POST   /api/v1/sessions/{id}/complete - Complete session
- POST   /api/v1/sessions/{id}/fail - Fail session
- GET    /api/v1/sessions/{id}/logs - Get session logs
- GET    /api/v1/sessions/{id}/report - Get session report

Session lifecycle is validated centrally in backend/app/services/session_service.py.
API routes are thin; the service layer owns transactions.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from .deps import get_db_session
from ..schemas import (
    AgentSessionCreate,
    AgentSessionRead,
    AgentSessionReport,
    AgentSessionLogRead,
    ErrorResponse,
)
from ..services.session_service import (
    complete_session,
    create_session,
    fail_session,
    get_session,
    get_session_logs,
    get_session_report,
    list_sessions,
    pause_session,
    resume_session,
    start_session,
    stop_session,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=AgentSessionRead,
    responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def create_session_endpoint(
    response: Response,
    session_data: AgentSessionCreate,
    db: Session = Depends(get_db_session),
) -> AgentSessionRead:
    """Create a new agent session with status 'created'."""
    try:
        result = create_session(db, session_data, actor="api")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=ErrorResponse(detail=str(exc), code="invalid_input").model_dump(),
        )
    response.status_code = status.HTTP_201_CREATED
    return result


@router.get("", response_model=list[AgentSessionRead])
def list_sessions_endpoint(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    status: Optional[str] = Query(None, description="Filter by session status"),
    agent_type: Optional[str] = Query(None, description="Filter by agent type"),
    incident_id: Optional[str] = Query(None, description="Filter by incident ID"),
    db: Session = Depends(get_db_session),
) -> list[AgentSessionRead]:
    """List sessions with optional filtering and pagination."""
    return list_sessions(
        db,
        skip=skip,
        limit=limit,
        status=status,
        agent_type=agent_type,
        incident_id=incident_id,
    )


@router.get(
    "/{session_id}",
    response_model=AgentSessionRead,
    responses={404: {"model": ErrorResponse}},
)
def get_session_endpoint(
    session_id: str,
    db: Session = Depends(get_db_session),
) -> AgentSessionRead:
    """Retrieve a single session by ID."""
    result = get_session(db, session_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorResponse(
                detail=f"Session {session_id} not found",
                code="not_found",
            ).model_dump(),
        )
    return result


@router.post(
    "/{session_id}/start",
    response_model=AgentSessionRead,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        400: {"model": ErrorResponse},
    },
)
def start_session_endpoint(
    session_id: str,
    db: Session = Depends(get_db_session),
) -> AgentSessionRead:
    """Transition session from 'created' to 'running'."""
    try:
        return start_session(db, session_id, actor="api")
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg:
            status_code = status.HTTP_404_NOT_FOUND
            code = "not_found"
        elif "terminal" in msg or "Invalid session transition" in msg:
            status_code = status.HTTP_409_CONFLICT
            code = "invalid_transition"
        else:
            status_code = status.HTTP_400_BAD_REQUEST
            code = "invalid_input"
        raise HTTPException(
            status_code=status_code,
            detail=ErrorResponse(detail=msg, code=code).model_dump(),
        )


@router.post(
    "/{session_id}/pause",
    response_model=AgentSessionRead,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        400: {"model": ErrorResponse},
    },
)
def pause_session_endpoint(
    session_id: str,
    db: Session = Depends(get_db_session),
) -> AgentSessionRead:
    """Transition session from 'running' to 'paused'."""
    try:
        return pause_session(db, session_id, actor="api")
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg:
            status_code = status.HTTP_404_NOT_FOUND
            code = "not_found"
        elif "terminal" in msg or "Invalid session transition" in msg:
            status_code = status.HTTP_409_CONFLICT
            code = "invalid_transition"
        else:
            status_code = status.HTTP_400_BAD_REQUEST
            code = "invalid_input"
        raise HTTPException(
            status_code=status_code,
            detail=ErrorResponse(detail=msg, code=code).model_dump(),
        )


@router.post(
    "/{session_id}/resume",
    response_model=AgentSessionRead,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        400: {"model": ErrorResponse},
    },
)
def resume_session_endpoint(
    session_id: str,
    db: Session = Depends(get_db_session),
) -> AgentSessionRead:
    """Transition session from 'paused' to 'running'."""
    try:
        return resume_session(db, session_id, actor="api")
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg:
            status_code = status.HTTP_404_NOT_FOUND
            code = "not_found"
        elif "terminal" in msg or "Invalid session transition" in msg:
            status_code = status.HTTP_409_CONFLICT
            code = "invalid_transition"
        else:
            status_code = status.HTTP_400_BAD_REQUEST
            code = "invalid_input"
        raise HTTPException(
            status_code=status_code,
            detail=ErrorResponse(detail=msg, code=code).model_dump(),
        )


@router.post(
    "/{session_id}/stop",
    response_model=AgentSessionRead,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        400: {"model": ErrorResponse},
    },
)
def stop_session_endpoint(
    session_id: str,
    db: Session = Depends(get_db_session),
) -> AgentSessionRead:
    """Transition session from 'running' or 'paused' to 'stopped'."""
    try:
        return stop_session(db, session_id, actor="api")
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg:
            status_code = status.HTTP_404_NOT_FOUND
            code = "not_found"
        elif "terminal" in msg or "Invalid session transition" in msg:
            status_code = status.HTTP_409_CONFLICT
            code = "invalid_transition"
        else:
            status_code = status.HTTP_400_BAD_REQUEST
            code = "invalid_input"
        raise HTTPException(
            status_code=status_code,
            detail=ErrorResponse(detail=msg, code=code).model_dump(),
        )


@router.post(
    "/{session_id}/complete",
    response_model=AgentSessionRead,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        400: {"model": ErrorResponse},
    },
)
def complete_session_endpoint(
    session_id: str,
    db: Session = Depends(get_db_session),
) -> AgentSessionRead:
    """Transition session from 'running' to 'completed'."""
    try:
        return complete_session(db, session_id, actor="api")
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg:
            status_code = status.HTTP_404_NOT_FOUND
            code = "not_found"
        elif "terminal" in msg or "Invalid session transition" in msg:
            status_code = status.HTTP_409_CONFLICT
            code = "invalid_transition"
        else:
            status_code = status.HTTP_400_BAD_REQUEST
            code = "invalid_input"
        raise HTTPException(
            status_code=status_code,
            detail=ErrorResponse(detail=msg, code=code).model_dump(),
        )


@router.post(
    "/{session_id}/fail",
    response_model=AgentSessionRead,
    responses={
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        400: {"model": ErrorResponse},
    },
)
def fail_session_endpoint(
    session_id: str,
    error_message: Optional[str] = Query(
        None, description="Optional failure message"
    ),
    db: Session = Depends(get_db_session),
) -> AgentSessionRead:
    """Transition session from 'running' or 'paused' to 'failed'."""
    try:
        return fail_session(db, session_id, error_message=error_message, actor="api")
    except ValueError as exc:
        msg = str(exc)
        if "not found" in msg:
            status_code = status.HTTP_404_NOT_FOUND
            code = "not_found"
        elif "terminal" in msg or "Invalid session transition" in msg:
            status_code = status.HTTP_409_CONFLICT
            code = "invalid_transition"
        else:
            status_code = status.HTTP_400_BAD_REQUEST
            code = "invalid_input"
        raise HTTPException(
            status_code=status_code,
            detail=ErrorResponse(detail=msg, code=code).model_dump(),
        )


@router.get(
    "/{session_id}/logs",
    response_model=list[AgentSessionLogRead],
    responses={404: {"model": ErrorResponse}},
)
def get_session_logs_endpoint(
    session_id: str,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db_session),
) -> list[AgentSessionLogRead]:
    """Return session logs in chronological order."""
    logs = get_session_logs(db, session_id, skip=skip, limit=limit)
    if logs is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorResponse(
                detail=f"Session {session_id} not found",
                code="not_found",
            ).model_dump(),
        )
    return logs


@router.get(
    "/{session_id}/report",
    response_model=AgentSessionReport,
    responses={404: {"model": ErrorResponse}},
)
def get_session_report_endpoint(
    session_id: str,
    db: Session = Depends(get_db_session),
) -> AgentSessionReport:
    """Return a session report summary."""
    report = get_session_report(db, session_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=ErrorResponse(
                detail=f"Session {session_id} not found",
                code="not_found",
            ).model_dump(),
        )
    return report
