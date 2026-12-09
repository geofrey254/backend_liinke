"""Scan attempts and successful event attendance records."""
from datetime import datetime, timezone
from sqlalchemy import DateTime, UniqueConstraint, Index, text
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ScanRecord(SQLModel, table=True):
    __tablename__ = "scan_records"
    __table_args__ = (
        Index("ix_scan_records_event_scanned_at", "event_id", "scanned_at"),
        Index("ix_scan_records_event_outcome", "event_id", "outcome"),
        Index(
            "uq_scan_records_one_accepted_zone_entry",
            "event_guest_id",
            "event_day_id",
            "zone_id",
            unique=True,
            postgresql_where=text("outcome = 'accepted' AND zone_id IS NOT NULL"),
            sqlite_where=text("outcome = 'accepted' AND zone_id IS NOT NULL"),
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    event_id: int = Field(foreign_key="events.id", nullable=False, index=True)
    event_day_id: int | None = Field(default=None, foreign_key="event_days.id", nullable=True, index=True)
    pass_id: int | None = Field(default=None, foreign_key="passes.id", nullable=True, index=True)
    event_guest_id: int | None = Field(default=None, foreign_key="event_guests.id", nullable=True, index=True)
    zone_id: int | None = Field(default=None, foreign_key="event_security_zones.id", nullable=True)
    scanned_by_user_id: int = Field(foreign_key="users.id", nullable=False, index=True)
    credential_fingerprint: str = Field(max_length=64, nullable=False)
    outcome: str = Field(max_length=20, nullable=False)  # accepted, rejected, duplicate
    reason: str | None = Field(default=None, max_length=120)
    scanned_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True), nullable=False)


class AttendanceRecord(SQLModel, table=True):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("event_day_id", "event_guest_id", name="uq_attendance_event_day_guest"),
        Index("ix_attendance_event_checked_in_at", "event_id", "checked_in_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    event_id: int = Field(foreign_key="events.id", nullable=False, index=True)
    event_day_id: int | None = Field(default=None, foreign_key="event_days.id", nullable=True, index=True)
    event_guest_id: int = Field(foreign_key="event_guests.id", nullable=False, index=True)
    pass_id: int = Field(foreign_key="passes.id", nullable=False, index=True)
    zone_id: int | None = Field(default=None, foreign_key="event_security_zones.id", nullable=True)
    checked_in_by_user_id: int = Field(foreign_key="users.id", nullable=False)
    checked_in_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True), nullable=False)
