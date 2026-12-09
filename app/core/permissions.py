"""Central permission catalogue and role defaults for organization workspaces."""
from app.models.organizationMembership import OrganizationRole, OrganizationMembership

PERMISSION_LABELS = {
    "scan_passes": "Scan and validate passes",
    "view_attendance": "View attendance and scan history",
    "manage_guests": "Register and manage guests",
    "manage_events": "Create and manage events",
    "manage_access": "Manage access levels and security zones",
    "manage_passes": "Issue and manage passes",
    "view_analytics": "View analytics",
    "manage_billing": "Manage billing",
    "manage_team": "Manage team members and invitations",
    "manage_organization": "Manage organization settings",
}

ROLE_DEFAULTS = {
    OrganizationRole.OWNER: list(PERMISSION_LABELS),
    OrganizationRole.ADMIN: [p for p in PERMISSION_LABELS if p not in {"manage_billing", "manage_team", "manage_organization"}],
    OrganizationRole.MEMBER: ["view_attendance"],
    OrganizationRole.SECURITY: ["scan_passes", "view_attendance"],
}

def effective_permissions(membership: OrganizationMembership) -> set[str]:
    if membership.role == OrganizationRole.OWNER:
        return set(PERMISSION_LABELS)
    if membership.permissions is not None:
        return set(membership.permissions)
    return set(ROLE_DEFAULTS.get(membership.role, []))

def has_permission(membership: OrganizationMembership, permission: str) -> bool:
    return permission in effective_permissions(membership)
