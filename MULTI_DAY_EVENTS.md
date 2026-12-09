# Multi-day event attendance

## Behaviour

- An event remains the registration boundary. A guest registers once and retains the same active pass across all scheduled days.
- `event_days` contains one row per local calendar date between `events.start_at` and `events.end_at`, using `events.timezone_name`.
- Day start/end times initially inherit the event's daily start/end time. Owners can adjust each day's entry window and optional daily capacity in the event schedule editor.
- Attendance is unique by `(event_day_id, event_guest_id)`. The same guest can therefore attend multiple days while duplicate check-ins on one day are rejected.
- Scan attempts reference `event_day_id`, including rejected and duplicate attempts where a day was selected.
- Registration status is not changed to `checked_in` after the first event-day check-in; attendance is tracked separately.
- Existing single-day records are assigned to their event day during the migration. Existing registrations and pass credentials are retained.

## API

- `GET /events/{event_id}/days` returns the event's generated days.
- `PATCH /events/{event_id}/days/{day_id}` updates a day's title, entry window, daily capacity, venue override or status. Requires `manage_events`.
- `POST /events/{event_id}/scans/validate` accepts `event_day_id` in addition to `qr_payload` and `zone_id`.
- Attendance dashboard, roster and scan/attendance list endpoints accept `event_day_id` filters.

## Operational rules

- The backend verifies that the selected day belongs to the selected event.
- Scanning is rejected before the day's opening time, after its closing time, or when the day is cancelled/completed.
- Daily capacity is enforced against unique daily attendance records.
- A guest may enter distinct authorized security zones on the same day; repeat admission to the same zone is rejected.
- Existing events with no configured start date do not get generated calendar days until a schedule is supplied. A legacy scanner call without any day record receives a compatibility Day 1 record.

## Migration

Run `alembic upgrade head` after deploying the backend. The migration adds `event_days`, adds `event_day_id` to scan and attendance records, backfills existing event dates and scan/attendance days, and changes uniqueness from event-wide attendance to per-day attendance.

## Current first-release boundaries

- All active event passes are valid on every scheduled event day. Per-guest selected-day or single-day entitlements are not part of this change yet.
- The default check-in rule is one general entry per guest per day. Authorized distinct security-zone visits can be logged separately, once per zone per day. A configurable leave-and-re-enter policy is not included yet.
- Daily capacity is enforced at check-in; the existing event capacity continues to govern overall registration.
