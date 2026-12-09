from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import select
from app.core.dependencies import get_current_membership, require_permission
from app.database.session import SessionDep
from app.models.event import Event
from app.models.eventDay import EventDay, EventDayResponse, EventDayUpdate
from app.models.organizationMembership import OrganizationMembership
from app.services.event_day_service import ensure_event_days

router = APIRouter()

@router.get("/events/{event_id}/days", response_model=list[EventDayResponse])
def list_event_days(event_id: int, db: SessionDep, membership: Annotated[OrganizationMembership, Depends(get_current_membership)]):
    event = db.exec(select(Event).where(Event.id == event_id, Event.organization_id == membership.organization_id)).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return ensure_event_days(db, event)

@router.patch("/events/{event_id}/days/{day_id}", response_model=EventDayResponse)
def update_event_day(event_id: int, day_id: int, payload: EventDayUpdate, db: SessionDep, membership: Annotated[OrganizationMembership, Depends(get_current_membership)], _: Annotated[None, Depends(require_permission("manage_events"))]):
    event = db.exec(select(Event).where(Event.id == event_id, Event.organization_id == membership.organization_id)).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    day = db.exec(select(EventDay).where(EventDay.id == day_id, EventDay.event_id == event_id)).first()
    if day is None:
        raise HTTPException(status_code=404, detail="Event day not found")
    updates = payload.model_dump(exclude_unset=True)
    next_start = updates.get("start_at", day.start_at)
    next_end = updates.get("end_at", day.end_at)
    if next_start and next_end and next_end <= next_start:
        raise HTTPException(status_code=422, detail="Day end time must be after its start time")
    for key, value in updates.items():
        setattr(day, key, value)
    db.add(day)
    db.commit()
    db.refresh(day)
    return day
