from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from sqlmodel import Session, select
from app.models.event import Event
from app.models.eventDay import EventDay, EventDayStatus
from app.models.scan import AttendanceRecord, ScanRecord


def event_zone(event: Event):
    try:
        return ZoneInfo(event.timezone_name or "UTC")
    except ZoneInfoNotFoundError:
        return ZoneInfo("UTC")


def ensure_event_days(db: Session, event: Event) -> list[EventDay]:
    """Create one EventDay for each local calendar date in the event range.

    Existing days are preserved so schedule edits cannot silently erase attendance.
    New dates are appended and day numbers remain stable.
    """
    zone = event_zone(event)
    if event.start_at:
        start = event.start_at.replace(tzinfo=zone) if event.start_at.tzinfo is None else event.start_at.astimezone(zone)
        end = event.end_at.replace(tzinfo=zone) if event.end_at and event.end_at.tzinfo is None else (event.end_at.astimezone(zone) if event.end_at else start)
        first, last = start.date(), end.date()
    else:
        return db.exec(select(EventDay).where(EventDay.event_id == event.id).order_by(EventDay.day_number)).all()

    existing = db.exec(select(EventDay).where(EventDay.event_id == event.id).order_by(EventDay.day_number)).all()
    has_activity = bool(
        db.exec(select(AttendanceRecord.id).where(AttendanceRecord.event_id == event.id).limit(1)).first()
        or db.exec(select(ScanRecord.id).where(ScanRecord.event_id == event.id).limit(1)).first()
    )
    expected_dates = set()
    cursor = first
    while cursor <= last:
        expected_dates.add(cursor)
        cursor += timedelta(days=1)
    existing_dates = {item.day_date for item in existing}
    if not has_activity and existing and existing_dates != expected_dates:
        for old_day in existing:
            db.delete(old_day)
        db.flush()
        existing = []
    # Once scans or attendance exist, historical day records are preserved.
    by_date = {item.day_date: item for item in existing}
    next_number = max((item.day_number for item in existing), default=0) + 1
    cursor = first
    while cursor <= last:
        if cursor not in by_date:
            local_start = datetime.combine(cursor, start.timetz().replace(tzinfo=None), tzinfo=zone)
            local_end = datetime.combine(cursor, end.timetz().replace(tzinfo=None), tzinfo=zone)
            if local_end <= local_start:
                local_end = datetime.combine(cursor, datetime.max.time().replace(microsecond=0), tzinfo=zone)
            day = EventDay(
                event_id=event.id,
                day_number=next_number,
                day_date=cursor,
                title=f"Day {next_number}",
                start_at=local_start.astimezone(timezone.utc),
                end_at=local_end.astimezone(timezone.utc),
                venue_name=event.venue_name,
                venue_address=event.venue_address,
                status=EventDayStatus.SCHEDULED,
            )
            db.add(day)
            by_date[cursor] = day
            next_number += 1
        cursor += timedelta(days=1)
    db.commit()
    return db.exec(select(EventDay).where(EventDay.event_id == event.id).order_by(EventDay.day_number)).all()
