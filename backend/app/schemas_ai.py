"""Pydantic contracts for the advisory IncidentForce AI assistant."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AIConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def non_whitespace_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message content must not be blank")
        return value


class AIChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_history: list[AIConversationMessage] = Field(default_factory=list, max_length=12)
    incident_id: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("message")
    @classmethod
    def non_whitespace_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message must not be blank")
        return value


class AIChatResponse(BaseModel):
    response: str = Field(min_length=1, max_length=12000)
    model: str
    usage: dict[str, int] | None = None
    context_summary: str


class StrictAIOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class GroundedFact(StrictAIOutput):
    fact: str = Field(min_length=1, max_length=1200)
    evidence_refs: list[str] = Field(min_length=1, max_length=10)


class RootCauseHypothesis(StrictAIOutput):
    hypothesis: str = Field(min_length=1, max_length=1200)
    rationale: str = Field(min_length=1, max_length=1600)
    evidence_refs: list[str] = Field(min_length=1, max_length=10)
    confidence: float = Field(ge=0, le=1)


class SupportingEvidence(StrictAIOutput):
    reference_id: str = Field(min_length=1, max_length=128)
    source: str = Field(min_length=1, max_length=128)
    detail: str = Field(min_length=1, max_length=1600)


class GroundedRecommendation(StrictAIOutput):
    recommendation: str = Field(min_length=1, max_length=1200)
    rationale: str = Field(min_length=1, max_length=1600)
    evidence_refs: list[str] = Field(min_length=1, max_length=10)


class AIInvestigationDraft(StrictAIOutput):
    summary: str = Field(min_length=1, max_length=3000)
    confirmed_facts: list[GroundedFact] = Field(max_length=20)
    root_cause_hypotheses: list[RootCauseHypothesis] = Field(max_length=10)
    supporting_evidence: list[SupportingEvidence] = Field(max_length=30)
    recommended_investigation_steps: list[GroundedRecommendation] = Field(max_length=20)
    recommended_recovery_actions: list[GroundedRecommendation] = Field(max_length=20)
    confidence: float = Field(ge=0, le=1)
    limitations: list[str] = Field(max_length=20)


class AIInvestigationResponse(AIInvestigationDraft):
    incident_id: str
