from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import select
from sqlalchemy import func

from app.core.dependencies import get_current_membership, require_permission
from app.database.session import SessionDep
from app.models.event import Event
from app.models.eventGuest import EventGuest, EventGuestStatus
from app.models.guest import Guest
from app.models.organizationMembership import OrganizationMembership
from app.models.scan import ScanRecord, AttendanceRecord
from app.models.eventDay import EventDay
from app.services.event_day_service import ensure_event_days
from app.models.securityZone import EventSecurityZone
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
    _: Annotated[None, Depends(require_permission("scan_passes"))],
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
        event_day_id=body.event_day_id,
    )


@router.get("/events/{event_id}/scans")
def list_event_scans(
    event_id: int,
    db: SessionDep,
    membership: Annotated[OrganizationMembership, Depends(get_current_membership)],
    _: Annotated[None, Depends(require_permission("view_attendance"))],
    limit: int = Query(default=50, ge=1, le=200),
    event_day_id: int | None = Query(default=None, gt=0),
):
    event = db.exec(select(Event).where(
        Event.id == event_id,
        Event.organization_id == membership.organization_id,
    )).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    statement = select(ScanRecord).where(ScanRecord.event_id == event_id)
    if event_day_id is not None:
        statement = statement.where(ScanRecord.event_day_id == event_day_id)
    rows = db.exec(statement.order_by(ScanRecord.scanned_at.desc()).limit(limit)).all()
    return rows


@router.get("/events/{event_id}/attendance")
def list_event_attendance(
    event_id: int,
    db: SessionDep,
    membership: Annotated[OrganizationMembership, Depends(get_current_membership)],
    _: Annotated[None, Depends(require_permission("view_attendance"))],
    limit: int = Query(default=100, ge=1, le=500),
    event_day_id: int | None = Query(default=None, gt=0),
):
    event = db.exec(select(Event).where(
        Event.id == event_id,
        Event.organization_id == membership.organization_id,
    )).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    statement = (
        select(AttendanceRecord, EventGuest, Guest)
        .join(EventGuest, AttendanceRecord.event_guest_id == EventGuest.id)
        .join(Guest, EventGuest.guest_id == Guest.id)
        .where(AttendanceRecord.event_id == event_id)
    )
    if event_day_id is not None:
        statement = statement.where(AttendanceRecord.event_day_id == event_day_id)
    rows = db.exec(statement.order_by(AttendanceRecord.checked_in_at.desc()).limit(limit)).all()
    return [
        {
            "id": attendance.id,
            "event_id": attendance.event_id,
            "event_day_id": attendance.event_day_id,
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
    _: Annotated[None, Depends(require_permission("scan_passes"))],
):
    """List events visible to any active organization member for scanner selection."""
    return db.exec(select(Event).where(
        Event.organization_id == membership.organization_id,
    ).order_by(Event.start_at.desc().nullslast(), Event.id.desc())).all()


@router.get("/events/{event_id}/attendance/dashboard")
def get_event_attendance_dashboard(
    event_id: int,
    db: SessionDep,
    membership: Annotated[OrganizationMembership, Depends(get_current_membership)],
    _: Annotated[None, Depends(require_permission("view_attendance"))],
    event_day_id: int | None = Query(default=None, gt=0),
):
    """Return organization-scoped attendance and entry metrics for one event day."""
    event = db.exec(select(Event).where(
        Event.id == event_id,
        Event.organization_id == membership.organization_id,
    )).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if event_day_id is None:
        days = ensure_event_days(db, event)
        if days:
            event_day_id = days[0].id

    eligible_statuses = (
        EventGuestStatus.REGISTERED,
        EventGuestStatus.CONFIRMED,
        EventGuestStatus.APPROVED,
        EventGuestStatus.CHECKED_IN,
    )
    eligible_guests = db.exec(
        select(func.count(EventGuest.id)).where(
            EventGuest.event_id == event_id,
            EventGuest.registration_status.in_(eligible_statuses),
        )
    ).one()
    checked_in = db.exec(
        select(func.count(AttendanceRecord.id)).where(
            AttendanceRecord.event_id == event_id,
            *([AttendanceRecord.event_day_id == event_day_id] if event_day_id else []),
        )
    ).one()
    accepted_scans = db.exec(
        select(func.count(ScanRecord.id)).where(
            ScanRecord.event_id == event_id,
            ScanRecord.outcome == "accepted",
            *([ScanRecord.event_day_id == event_day_id] if event_day_id else []),
        )
    ).one()
    rejected_scans = db.exec(
        select(func.count(ScanRecord.id)).where(
            ScanRecord.event_id == event_id,
            ScanRecord.outcome == "rejected",
            *([ScanRecord.event_day_id == event_day_id] if event_day_id else []),
        )
    ).one()
    duplicate_scans = db.exec(
        select(func.count(ScanRecord.id)).where(
            ScanRecord.event_id == event_id,
            ScanRecord.outcome == "duplicate",
            *([ScanRecord.event_day_id == event_day_id] if event_day_id else []),
        )
    ).one()
    zone_entries = db.exec(
        select(func.count(ScanRecord.id)).where(
            ScanRecord.event_id == event_id,
            ScanRecord.outcome == "accepted",
            ScanRecord.zone_id.is_not(None),
            *([ScanRecord.event_day_id == event_day_id] if event_day_id else []),
        )
    ).one()

    recent_rows = db.exec(
        select(ScanRecord, Guest.full_name, EventSecurityZone.name)
        .outerjoin(EventGuest, ScanRecord.event_guest_id == EventGuest.id)
        .outerjoin(Guest, EventGuest.guest_id == Guest.id)
        .outerjoin(EventSecurityZone, ScanRecord.zone_id == EventSecurityZone.id)
        .where(ScanRecord.event_id == event_id)
        .where(ScanRecord.event_day_id == event_day_id if event_day_id else True)
        .order_by(ScanRecord.scanned_at.desc())
        .limit(12)
    ).all()

    return {
        "event_id": event_id,
        "event_day_id": event_day_id,
        "eligible_guests": eligible_guests,
        "checked_in": checked_in,
        "not_checked_in": max(eligible_guests - checked_in, 0),
        "attendance_rate": round((checked_in / eligible_guests) * 100, 1) if eligible_guests else 0,
        "accepted_scans": accepted_scans,
        "rejected_scans": rejected_scans,
        "duplicate_scans": duplicate_scans,
        "zone_entries": zone_entries,
        "recent_scans": [
            {
                "id": scan.id,
                "guest_name": guest_name or "Unidentified guest",
                "outcome": scan.outcome,
                "reason": scan.reason,
                "zone_name": zone_name,
                "scanned_at": scan.scanned_at,
            }
            for scan, guest_name, zone_name in recent_rows
        ],
    }


@router.get("/events/{event_id}/attendance/roster")
def get_event_attendance_roster(
    event_id: int,
    db: SessionDep,
    membership: Annotated[OrganizationMembership, Depends(get_current_membership)],
    _: Annotated[None, Depends(require_permission("view_attendance"))],
    event_day_id: int | None = Query(default=None, gt=0),
):
    """Return eligible event guests with their unique attendance state."""
    event = db.exec(select(Event).where(
        Event.id == event_id,
        Event.organization_id == membership.organization_id,
    )).first()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    if event_day_id is None:
        days = ensure_event_days(db, event)
        if days:
            event_day_id = days[0].id

    eligible_statuses = (
        EventGuestStatus.REGISTERED,
        EventGuestStatus.CONFIRMED,
        EventGuestStatus.APPROVED,
        EventGuestStatus.CHECKED_IN,
    )
    attendance_join = (AttendanceRecord.event_guest_id == EventGuest.id)
    if event_day_id is not None:
        attendance_join = (attendance_join) & (AttendanceRecord.event_day_id == event_day_id)
    rows = db.exec(
        select(EventGuest, Guest, AttendanceRecord)
        .join(Guest, EventGuest.guest_id == Guest.id)
        .outerjoin(AttendanceRecord, attendance_join)
        .where(
            EventGuest.event_id == event_id,
            EventGuest.registration_status.in_(eligible_statuses),
        )
        .order_by(Guest.full_name.asc())
    ).all()
    return [
        {
            "id": registration.id,
            "event_day_id": attendance.event_day_id if attendance else event_day_id,
            "guest_id": guest.id,
            "guest_name": guest.full_name,
            "email": guest.email,
            "registration_status": registration.registration_status,
            "checked_in_at": attendance.checked_in_at if attendance else None,
        }
        for registration, guest, attendance in rows
    ]
