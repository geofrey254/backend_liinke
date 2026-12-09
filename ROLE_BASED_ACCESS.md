# Organization role-based access

Apply the database migration with `alembic upgrade head` before deploying the updated API.

## Built-in defaults
- **Owner**: all permissions; owner permissions cannot be overridden.
- **Admin**: event, guest, access-control, pass, scan, attendance, and analytics operations.
- **Member**: attendance viewing by default.
- **Security**: pass scanning and attendance viewing; no workspace administration.

Owners can override a non-owner membership's permission list from Team → Customize access. A stored permission list replaces that role's defaults, allowing least-privilege custom roles. The permission catalogue is centralized in `app/core/permissions.py`; add new capabilities there and guard their API endpoints with `Depends(require_permission("permission_key"))`.

Team invitations are gated by `manage_team`; owners receive it by default, and can explicitly delegate it. Ownership transfer and direct membership/role administration remain owner-only.
