from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import select

from app.core.dependencies import get_current_membership
from app.database.session import SessionDep
from app.models.event import Event
from app.models.eventGuest import EventGuest
from app.models.guest import Guest
from app.models.organizationMembership import OrganizationMembership
from app.models.scan import ScanRecord, AttendanceRecord
from app.schemas.scanning import ScanValidateRequest, ScanValidateResponse
from app.services.scanning_service import validate_and_check_in

router = APIRouter()


@router.post(
    "/events/{event_id}/scans/validate",
    response_model=ScanValidateResponse,
)
def validate_event_pass(
    event_id: int,
    body: ScanValidateRequest,
    db: SessionDep,
    membership: Annotated[OrganizationMembership, Depends(get_current_membership)],
):
    event = db.exec(select(Event).where(
        Event.id == event_id,
        Event.organization_id == membership.organization_id,
    )).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    return validate_and_check_in(
        db,
        event=event,
        user_id=membership.user_id,
        qr_payload=body.qr_payload,
        zone_id=body.zone_id,
    )


@router.get("/events/{event_id}/scans")
def list_event_scans(
    event_id: int,
    db: SessionDep,
    membership: Annotated[OrganizationMembership, Depends(get_current_membership)],
    limit: int = Query(default=50, ge=1, le=200),
):
    event = db.exec(select(Event).where(
        Event.id == event_id,
        Event.organization_id == membership.organization_id,
    )).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    rows = db.exec(select(ScanRecord).where(
        ScanRecord.event_id == event_id,
    ).order_by(ScanRecord.scanned_at.desc()).limit(limit)).all()
    return rows


@router.get("/events/{event_id}/attendance")
def list_event_attendance(
    event_id: int,
    db: SessionDep,
    membership: Annotated[OrganizationMembership, Depends(get_current_membership)],
    limit: int = Query(default=100, ge=1, le=500),
):
    event = db.exec(select(Event).where(
        Event.id == event_id,
        Event.organization_id == membership.organization_id,
    )).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    rows = db.exec(
        select(AttendanceRecord, EventGuest, Guest)
        .join(EventGuest, AttendanceRecord.event_guest_id == EventGuest.id)
        .join(Guest, EventGuest.guest_id == Guest.id)
        .where(AttendanceRecord.event_id == event_id)
        .order_by(AttendanceRecord.checked_in_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": attendance.id,
            "event_id": attendance.event_id,
            "event_guest_id": attendance.event_guest_id,
            "pass_id": attendance.pass_id,
            "zone_id": attendance.zone_id,
            "guest_id": guest.id,
            "guest_name": guest.full_name,
            "email": guest.email,
            "checked_in_by_user_id": attendance.checked_in_by_user_id,
            "checked_in_at": attendance.checked_in_at,
        }
        for attendance, registration, guest in rows
    ]


@router.get("/scanning/events")
def list_scannable_events(
    db: SessionDep,
    membership: Annotated[OrganizationMembership, Depends(get_current_membership)],
):
    """List events visible to any active organization member for scanner selection."""
    return db.exec(select(Event).where(
        Event.organization_id == membership.organization_id,
    ).order_by(Event.start_at.desc().nullslast(), Event.id.desc())).all()
