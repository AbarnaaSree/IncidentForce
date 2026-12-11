"""Read-only chat and incident investigation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .deps import get_db_session
from ..schemas import ErrorResponse
from ..schemas_ai import (
    AIChatRequest,
    AIChatResponse,
    AIInvestigationDraft,
    AIInvestigationResponse,
)
from ..services.ai_context_service import build_incident_context, incident_context_summary
from ..services.ai_service import AIService, AIServiceError, get_ai_service


router = APIRouter(prefix="/ai", tags=["ai"])


def _raise_ai_error(error: AIServiceError) -> None:
    raise HTTPException(
        status_code=error.status_code,
        detail=ErrorResponse(detail=error.message, code=error.code).model_dump(),
    )


def _raise_incident_not_found(incident_id: str) -> None:
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=ErrorResponse(
            detail=f"Incident {incident_id} not found",
            code="not_found",
        ).model_dump(),
    )


@router.post("/chat", response_model=AIChatResponse)
def chat(
    request: AIChatRequest,
    db: Session = Depends(get_db_session),
    ai_service: AIService = Depends(get_ai_service),
) -> AIChatResponse:
    """Answer an advisory question, optionally grounded in one incident."""
    context = None
    if request.incident_id is not None:
        context = build_incident_context(db, request.incident_id)
        if context is None:
            _raise_incident_not_found(request.incident_id)

    summary = incident_context_summary(context) if context else (
        "No incident context was requested; no operational records were included. "
        "Graph data was not queried."
    )
    try:
        completion = ai_service.chat(
            request.message,
            [message.model_dump() for message in request.conversation_history],
            context,
        )
    except AIServiceError as error:
        _raise_ai_error(error)

    return AIChatResponse(
        response=completion.response,
        model=completion.model,
        usage=completion.usage,
        context_summary=summary,
    )


@router.post(
    "/incidents/{incident_id}/investigate",
    response_model=AIInvestigationResponse,
)
def investigate_incident(
    incident_id: str,
    db: Session = Depends(get_db_session),
    ai_service: AIService = Depends(get_ai_service),
) -> AIInvestigationResponse:
    """Analyze bounded evidence for an existing incident; performs no writes."""
    context = build_incident_context(db, incident_id)
    if context is None:
        _raise_incident_not_found(incident_id)

    try:
        draft, _completion = ai_service.investigate(context, AIInvestigationDraft)
    except AIServiceError as error:
        _raise_ai_error(error)

    return AIInvestigationResponse(incident_id=incident_id, **draft.model_dump())
