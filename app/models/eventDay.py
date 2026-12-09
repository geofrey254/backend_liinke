"""A scheduled calendar day belonging to an event."""
from datetime import date, datetime, timezone
from enum import StrEnum
from sqlalchemy import Date, DateTime, UniqueConstraint, CheckConstraint
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class EventDayStatus(StrEnum):
    SCHEDULED = "scheduled"
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class EventDay(SQLModel, table=True):
    __tablename__ = "event_days"
    __table_args__ = (
        UniqueConstraint("event_id", "day_number", name="uq_event_days_event_number"),
        UniqueConstraint("event_id", "day_date", name="uq_event_days_event_date"),
        CheckConstraint("day_number > 0", name="ck_event_days_positive_number"),
        CheckConstraint("capacity IS NULL OR capacity >= 0", name="ck_event_days_capacity_nonnegative"),
        CheckConstraint("end_at IS NULL OR start_at IS NULL OR end_at > start_at", name="ck_event_days_valid_time"),
    )

    id: int | None = Field(default=None, primary_key=True)
    event_id: int = Field(foreign_key="events.id", nullable=False, index=True)
    day_number: int = Field(nullable=False)
    day_date: date = Field(sa_type=Date, nullable=False)
    title: str = Field(max_length=120, nullable=False)
    start_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    end_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    capacity: int | None = Field(default=None, ge=0)
    venue_name: str | None = Field(default=None, max_length=200)
    venue_address: str | None = Field(default=None, max_length=500)
    status: str = Field(default=EventDayStatus.SCHEDULED.value, max_length=20, nullable=False)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True), nullable=False)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"onupdate": utc_now})


class EventDayResponse(SQLModel):
    id: int
    event_id: int
    day_number: int
    day_date: date
    title: str
    start_at: datetime | None
    end_at: datetime | None
    capacity: int | None
    venue_name: str | None
    venue_address: str | None
    status: EventDayStatus

class EventDayUpdate(SQLModel):
    title: str | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    capacity: int | None = Field(default=None, ge=0)
    venue_name: str | None = None
    venue_address: str | None = None
    status: EventDayStatus | None = None
