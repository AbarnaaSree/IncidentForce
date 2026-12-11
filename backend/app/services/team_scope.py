"""Apply request-selected team scope to operational ORM reads and new writes."""
from sqlalchemy import event, select
from sqlalchemy.orm import Session, with_loader_criteria

from ..models import AgentSession, AgentSessionLog, Alert, Incident, IncidentEvent, Website, WebsiteCheck


@event.listens_for(Session, "do_orm_execute")
def _scope_team_selects(execute_state):
    team_id = execute_state.session.info.get("team_id")
    if not team_id or not execute_state.is_select:
        return
    execute_state.statement = execute_state.statement.options(
        with_loader_criteria(Incident, lambda model: model.team_id == team_id, include_aliases=True),
        with_loader_criteria(AgentSession, lambda model: model.team_id == team_id, include_aliases=True),
        with_loader_criteria(Website, lambda model: model.team_id == team_id, include_aliases=True),
        with_loader_criteria(IncidentEvent, lambda model: model.incident_id.in_(select(Incident.__table__.c.id).where(Incident.__table__.c.team_id == team_id)), include_aliases=True),
        with_loader_criteria(Alert, lambda model: model.incident_id.in_(select(Incident.__table__.c.id).where(Incident.__table__.c.team_id == team_id)), include_aliases=True),
        with_loader_criteria(AgentSessionLog, lambda model: model.session_id.in_(select(AgentSession.__table__.c.id).where(AgentSession.__table__.c.team_id == team_id)), include_aliases=True),
        with_loader_criteria(WebsiteCheck, lambda model: model.website_id.in_(select(Website.__table__.c.id).where(Website.__table__.c.team_id == team_id)), include_aliases=True),
    )


@event.listens_for(Session, "before_flush")
def _assign_team_to_new_resources(session, flush_context, instances):
    team_id = session.info.get("team_id")
    if not team_id:
        return
    for item in session.new:
        if isinstance(item, (Incident, AgentSession, Website)) and item.team_id is None:
            item.team_id = team_id
        if isinstance(item, AgentSession) and item.incident_id:
            incident = session.get(Incident, item.incident_id)
            if incident is None:
                raw_team = session.connection().execute(select(Incident.team_id).where(Incident.id == item.incident_id)).scalar_one_or_none()
                if raw_team is not None:
                    raise ValueError("Linked incident does not belong to the selected team")
            elif incident.team_id != team_id:
                raise ValueError("Linked incident does not belong to the selected team")
