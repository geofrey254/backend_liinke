from datetime import datetime
from pydantic import BaseModel, Field


class ScanValidateRequest(BaseModel):
    qr_payload: str = Field(min_length=1, max_length=2048)
    zone_id: int | None = Field(default=None, gt=0)
    event_day_id: int | None = Field(default=None, gt=0)


class ScanValidateResponse(BaseModel):
    outcome: str
    reason: str | None = None
    message: str
    event_id: int
    event_day_id: int | None = None
    event_day: str | None = None
    pass_id: int | None = None
    event_guest_id: int | None = None
    guest_name: str | None = None
    access_level: str | None = None
    scanned_at: datetime


class ScanRecordResponse(BaseModel):
    id: int
    event_id: int
    event_day_id: int | None = None
    pass_id: int | None
    event_guest_id: int | None
    zone_id: int | None
    scanned_by_user_id: int
    outcome: str
    reason: str | None
    scanned_at: datetime
