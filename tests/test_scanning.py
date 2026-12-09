import unittest
from datetime import datetime, timezone, timedelta

from fastapi import HTTPException
from sqlmodel import SQLModel, Session, create_engine, select

import app.models
from app.models.event import Event, EventStatus
from app.models.eventAccessLevel import EventAccessLevel
from app.models.eventAccessLevelZone import EventAccessLevelZone
from app.models.securityZone import EventSecurityZone
from app.models.eventGuest import EventGuest, EventGuestStatus
from app.models.guest import Guest
from app.models.passes import Pass, PassStatus
from app.models.scan import AttendanceRecord, ScanRecord
from app.models.eventDay import EventDay
from app.models.user import User
from app.services.pass_service import token_hash
from app.services.scanning_service import validate_and_check_in


class ScanningServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine("sqlite://")
        SQLModel.metadata.create_all(cls.engine)

    def setUp(self):
        self.connection = self.engine.connect()
        self.transaction = self.connection.begin()
        self.db = Session(bind=self.connection)
        self.user = User(email=f"operator-{id(self)}@example.test", hashed_password="hash")
        self.db.add(self.user)
        self.db.flush()
        self.event = Event(organization_id=1, name="Test Event", slug=f"test-{id(self)}", status=EventStatus.PUBLISHED)
        self.db.add(self.event)
        self.db.flush()
        self.guest = Guest(organization_id=1, full_name="Jane Guest", email="jane@example.test")
        self.db.add(self.guest)
        self.db.flush()
        self.registration = EventGuest(event_id=self.event.id, guest_id=self.guest.id, registration_status=EventGuestStatus.REGISTERED)
        self.db.add(self.registration)
        self.db.flush()
        self.token = "test-qr-token-value"
        self.pass_item = Pass(event_guest_id=self.registration.id, code=f"LK-{id(self)}", pass_token_hash=token_hash(self.token), status=PassStatus.ACTIVE)
        self.db.add(self.pass_item)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.transaction.rollback()
        self.connection.close()

    def test_valid_pass_creates_attendance_and_scan(self):
        result = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=f"LIINKE:PASS:{self.token}")
        self.assertEqual("accepted", result["outcome"])
        self.assertEqual("Jane Guest", result["guest_name"])
        self.assertEqual(1, len(self.db.exec(select(AttendanceRecord)).all()))
        self.assertEqual(1, len(self.db.exec(select(ScanRecord).where(ScanRecord.outcome == "accepted")).all()))
        self.assertEqual(EventGuestStatus.REGISTERED, self.db.get(EventGuest, self.registration.id).registration_status)

    def test_second_scan_is_duplicate_and_does_not_create_second_attendance(self):
        payload = f"LIINKE:PASS:{self.token}"
        validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload)
        result = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload)
        self.assertEqual("duplicate", result["outcome"])
        self.assertEqual(1, len(self.db.exec(select(AttendanceRecord)).all()))
        self.assertEqual(1, len(self.db.exec(select(ScanRecord).where(ScanRecord.outcome == "duplicate")).all()))


    def test_same_pass_can_check_in_on_multiple_event_days(self):
        first_day = self.db.exec(select(EventDay).where(EventDay.event_id == self.event.id)).first()
        second_day = EventDay(event_id=self.event.id, day_number=2, day_date=first_day.day_date + timedelta(days=1), title="Day 2")
        self.db.add(second_day)
        self.db.commit()
        payload = f"LIINKE:PASS:{self.token}"
        first = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload, event_day_id=first_day.id)
        second = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload, event_day_id=second_day.id)
        self.assertEqual("accepted", first["outcome"])
        self.assertEqual("accepted", second["outcome"])
        self.assertEqual(2, len(self.db.exec(select(AttendanceRecord).where(AttendanceRecord.event_guest_id == self.registration.id)).all()))
        self.assertEqual(EventGuestStatus.REGISTERED, self.db.get(EventGuest, self.registration.id).registration_status)

    def test_same_pass_is_duplicate_within_same_event_day_only(self):
        payload = f"LIINKE:PASS:{self.token}"
        first = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload)
        duplicate = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload)
        self.assertEqual("accepted", first["outcome"])
        self.assertEqual("duplicate", duplicate["outcome"])
        self.assertEqual("already_checked_in_today", duplicate["reason"])

    def test_invalid_qr_is_logged_without_attendance(self):
        result = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload="NOT-A-LIINKE-CODE")
        self.assertEqual("rejected", result["outcome"])
        self.assertEqual("invalid_qr_format", result["reason"])
        self.assertEqual(0, len(self.db.exec(select(AttendanceRecord)).all()))
        self.assertEqual(1, len(self.db.exec(select(ScanRecord)).all()))

    def _add_zone_access(self, code="MAIN", name="Main Hall"):
        access = EventAccessLevel(event_id=self.event.id, name="VIP", code=f"VIP-{id(self)}")
        zone = EventSecurityZone(event_id=self.event.id, name=name, code=f"{code}-{id(self)}", is_active=True)
        self.db.add(access)
        self.db.add(zone)
        self.db.flush()
        self.registration.access_level_id = access.id
        self.db.add(EventAccessLevelZone(access_level_id=access.id, zone_id=zone.id))
        self.db.commit()
        return access, zone

    def test_zone_permission_is_enforced(self):
        _, zone = self._add_zone_access()
        restricted = EventSecurityZone(event_id=self.event.id, name="Restricted", code=f"RESTRICTED-{id(self)}", is_active=True)
        self.db.add(restricted)
        self.db.commit()
        result = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=f"LIINKE:PASS:{self.token}", zone_id=restricted.id)
        self.assertEqual("rejected", result["outcome"])
        self.assertEqual("zone_access_denied", result["reason"])
        self.assertEqual(0, len(self.db.exec(select(AttendanceRecord)).all()))

    def test_guest_can_enter_distinct_authorized_zones_once_each(self):
        access, first_zone = self._add_zone_access("MAIN", "Main Hall")
        second_zone = EventSecurityZone(event_id=self.event.id, name="VIP Lounge", code=f"VIP-LOUNGE-{id(self)}", is_active=True)
        self.db.add(second_zone)
        self.db.flush()
        self.db.add(EventAccessLevelZone(access_level_id=access.id, zone_id=second_zone.id))
        self.db.commit()
        payload = f"LIINKE:PASS:{self.token}"

        first = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload, zone_id=first_zone.id)
        second = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload, zone_id=second_zone.id)
        repeated = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=payload, zone_id=second_zone.id)

        self.assertEqual("accepted", first["outcome"])
        self.assertEqual("accepted", second["outcome"])
        self.assertEqual("duplicate", repeated["outcome"])
        self.assertEqual(1, len(self.db.exec(select(AttendanceRecord)).all()))
        self.assertEqual(2, len(self.db.exec(select(ScanRecord).where(ScanRecord.outcome == "accepted")).all()))

    def test_pass_for_different_event_is_rejected_without_leaking_foreign_pass_id(self):
        other_event = Event(organization_id=2, name="Other Event", slug=f"other-{id(self)}")
        self.db.add(other_event)
        self.db.flush()
        other_guest = Guest(organization_id=2, full_name="Other Guest")
        self.db.add(other_guest)
        self.db.flush()
        other_registration = EventGuest(event_id=other_event.id, guest_id=other_guest.id, registration_status=EventGuestStatus.REGISTERED)
        self.db.add(other_registration)
        self.db.flush()
        foreign_token = "foreign-event-qr-token"
        foreign_pass = Pass(event_guest_id=other_registration.id, code=f"LK-OTHER-{id(self)}", pass_token_hash=token_hash(foreign_token), status=PassStatus.ACTIVE)
        self.db.add(foreign_pass)
        self.db.commit()

        result = validate_and_check_in(self.db, event=self.event, user_id=self.user.id, qr_payload=f"LIINKE:PASS:{foreign_token}")
        self.assertEqual("rejected", result["outcome"])
        self.assertEqual("wrong_event", result["reason"])
        self.assertIsNone(result["pass_id"])
        attempt = self.db.exec(select(ScanRecord).order_by(ScanRecord.id.desc())).first()
        self.assertIsNone(attempt.pass_id)
        self.assertIsNone(attempt.event_guest_id)
        self.assertEqual(0, len(self.db.exec(select(AttendanceRecord)).all()))


if __name__ == "__main__":
    unittest.main()
