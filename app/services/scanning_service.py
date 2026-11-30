"""Validate Liinke QR passes and record event entry attempts."""
import hashlib
import hmac
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models.event import Event
from app.models.eventAccessLevel import EventAccessLevel
from app.models.eventAccessLevelZone import EventAccessLevelZone
from app.models.eventGuest import EventGuest, EventGuestStatus
from app.models.guest import Guest
from app.models.passes import Pass, PassStatus
from app.models.scan import AttendanceRecord, ScanRecord
from app.models.securityZone import EventSecurityZone

QR_PREFIX = "LIINKE:PASS:"


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalise_dt(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _write_attempt(
    db: Session,
    *,
    event_id: int,
    user_id: int,
    fingerprint: str,
    outcome: str,
    reason: str | None,
    pass_id: int | None = None,
    event_guest_id: int | None = None,
    zone_id: int | None = None,
) -> ScanRecord:
    record = ScanRecord(
        event_id=event_id,
        pass_id=pass_id,
        event_guest_id=event_guest_id,
        zone_id=zone_id,
        scanned_by_user_id=user_id,
        credential_fingerprint=fingerprint,
        outcome=outcome,
        reason=reason,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def validate_and_check_in(
    db: Session,
    *,
    event: Event,
    user_id: int,
    qr_payload: str,
    zone_id: int | None = None,
) -> dict:
    """Validate a QR payload for an already-authorized event.

    Invalid/duplicate attempts are persisted as scan records. Only a successful
    validation creates an AttendanceRecord and changes EventGuest status.
    """
    scanned_at = datetime.now(timezone.utc)
    fingerprint = _fingerprint(qr_payload)

    def reject(reason: str, message: str, *, item: Pass | None = None,
               registration: EventGuest | None = None, guest: Guest | None = None,
               access_name: str | None = None, outcome: str = "rejected") -> dict:
        _write_attempt(
            db,
            event_id=event.id,
            user_id=user_id,
            fingerprint=fingerprint,
            outcome=outcome,
            reason=reason,
            pass_id=item.id if item else None,
            event_guest_id=registration.id if registration else None,
            zone_id=zone_id,
        )
        return {
            "outcome": outcome,
            "reason": reason,
            "message": message,
            "event_id": event.id,
            "pass_id": item.id if item else None,
            "event_guest_id": registration.id if registration else None,
            "guest_name": guest.full_name if guest else None,
            "access_level": access_name,
            "scanned_at": scanned_at,
        }

    if not qr_payload.startswith(QR_PREFIX):
        return reject("invalid_qr_format", "This is not a valid Liinke event pass.")

    credential = qr_payload[len(QR_PREFIX):].strip()
    if not credential:
        return reject("empty_credential", "The QR code does not contain a pass credential.")

    from app.services.pass_service import token_hash
    credential_hash = token_hash(credential)
    item = db.exec(select(Pass).where(Pass.pass_token_hash == credential_hash)).first()
    if item is None or not hmac.compare_digest(item.pass_token_hash, credential_hash):
        return reject("unknown_pass", "This pass could not be found.")

    registration = db.get(EventGuest, item.event_guest_id)
    if registration is None or registration.event_id != event.id:
        return reject("wrong_event", "This pass is not valid for the selected event.")

    guest = db.get(Guest, registration.guest_id)
    if guest is None or guest.organization_id != event.organization_id:
        return reject("guest_not_found", "The guest record could not be verified.", item=item, registration=registration)

    access = db.get(EventAccessLevel, registration.access_level_id) if registration.access_level_id else None
    access_name = access.name if access else None
    if access is not None and not access.is_active:
        return reject("access_level_inactive", "This guest's access level is inactive.", item=item, registration=registration, guest=guest, access_name=access_name)

    if item.status != PassStatus.ACTIVE:
        return reject("pass_not_active", "This pass is revoked or inactive.", item=item, registration=registration, guest=guest, access_name=access_name)

    if item.expires_at and _normalise_dt(item.expires_at) <= scanned_at:
        return reject("pass_expired", "This pass has expired.", item=item, registration=registration, guest=guest, access_name=access_name)

    already_checked_in = registration.registration_status == EventGuestStatus.CHECKED_IN
    eligible = {EventGuestStatus.REGISTERED, EventGuestStatus.CONFIRMED, EventGuestStatus.APPROVED}
    if not already_checked_in and registration.registration_status not in eligible:
        return reject("registration_not_eligible", "This guest is not approved for entry.", item=item, registration=registration, guest=guest, access_name=access_name)

    active_zones = db.exec(select(EventSecurityZone).where(
        EventSecurityZone.event_id == event.id,
        EventSecurityZone.is_active.is_(True),
    )).all()
    if zone_id is None and active_zones:
        return reject("zone_required", "Select the security zone for this entry.", item=item, registration=registration, guest=guest, access_name=access_name)
    if already_checked_in and zone_id is None:
        return reject("already_checked_in", "This guest has already checked in.", item=item, registration=registration, guest=guest, access_name=access_name, outcome="duplicate")

    if zone_id is not None:
        zone = db.exec(select(EventSecurityZone).where(
            EventSecurityZone.id == zone_id,
            EventSecurityZone.event_id == event.id,
            EventSecurityZone.is_active.is_(True),
        )).first()
        if zone is None:
            return reject("invalid_zone", "The selected security zone is not active for this event.", item=item, registration=registration, guest=guest, access_name=access_name)
        if registration.access_level_id is None:
            return reject("zone_access_denied", "This guest has no access level for the selected zone.", item=item, registration=registration, guest=guest, access_name=access_name)
        permitted = db.exec(select(EventAccessLevelZone).where(
            EventAccessLevelZone.access_level_id == registration.access_level_id,
            EventAccessLevelZone.zone_id == zone.id,
        )).first()
        if permitted is None:
            return reject("zone_access_denied", "This guest is not authorized for the selected security zone.", item=item, registration=registration, guest=guest, access_name=access_name)

        if already_checked_in:
            prior_zone_entry = db.exec(select(ScanRecord).where(
                ScanRecord.event_guest_id == registration.id,
                ScanRecord.zone_id == zone_id,
                ScanRecord.outcome == "accepted",
            )).first()
            if prior_zone_entry:
                return reject("already_entered_zone", "This guest has already been admitted to this security zone.", item=item, registration=registration, guest=guest, access_name=access_name, outcome="duplicate")

            # Event attendance is recorded once. Subsequent authorized zone
            # entries are recorded as accepted scans, not second check-ins.
            try:
                _write_attempt(
                    db, event_id=event.id, user_id=user_id,
                    fingerprint=fingerprint, outcome="accepted",
                    reason="zone_access_granted", pass_id=item.id,
                    event_guest_id=registration.id, zone_id=zone_id,
                )
            except IntegrityError:
                db.rollback()
                return reject("already_entered_zone", "This guest has already been admitted to this security zone.", item=item, registration=registration, guest=guest, access_name=access_name, outcome="duplicate")
            return {
                "outcome": "accepted",
                "reason": "zone_access_granted",
                "message": "Zone access approved.",
                "event_id": event.id,
                "pass_id": item.id,
                "event_guest_id": registration.id,
                "guest_name": guest.full_name,
                "access_level": access_name,
                "scanned_at": scanned_at,
            }

    # Unique constraints on event_guest_id and pass_id protect against two
    # scanners accepting the same pass at nearly the same time.
    attendance = AttendanceRecord(
        event_id=event.id,
        event_guest_id=registration.id,
        pass_id=item.id,
        zone_id=zone_id,
        checked_in_by_user_id=user_id,
        checked_in_at=scanned_at,
    )
    attempt = ScanRecord(
        event_id=event.id,
        pass_id=item.id,
        event_guest_id=registration.id,
        zone_id=zone_id,
        scanned_by_user_id=user_id,
        credential_fingerprint=fingerprint,
        outcome="accepted",
        reason=None,
        scanned_at=scanned_at,
    )
    registration.registration_status = EventGuestStatus.CHECKED_IN
    db.add(attendance)
    db.add(attempt)
    db.add(registration)
    try:
        db.commit()
        db.refresh(attempt)
    except IntegrityError:
        db.rollback()
        current_registration = db.get(EventGuest, item.event_guest_id)
        if current_registration and current_registration.registration_status == EventGuestStatus.CHECKED_IN:
            return reject("already_checked_in", "This guest has already checked in.", item=item, registration=current_registration, guest=guest, access_name=access_name, outcome="duplicate")
        raise HTTPException(status_code=409, detail="The check-in could not be completed. Please scan again.") from None

    return {
        "outcome": "accepted",
        "reason": None,
        "message": "Entry approved. Guest checked in successfully.",
        "event_id": event.id,
        "pass_id": item.id,
        "event_guest_id": registration.id,
        "guest_name": guest.full_name,
        "access_level": access_name,
        "scanned_at": scanned_at,
    }
