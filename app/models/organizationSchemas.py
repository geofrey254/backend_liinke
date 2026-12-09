from sqlmodel import SQLModel

from app.models.organization import OrganizationResponse
from app.models.organizationMembership import (
    OrganizationMembershipResponse,
)


class OrganizationMembershipWithOrganization(
    OrganizationMembershipResponse
):
    organization: OrganizationResponse


class CurrentOrganizationMembershipResponse(OrganizationMembershipResponse):
    effective_permissions: list[str] = []


class CurrentOrganizationResponse(SQLModel):
    organization: OrganizationResponse
    membership: CurrentOrganizationMembershipResponse

class OrganizationTeamMemberResponse(OrganizationMembershipResponse):
    email: str
    full_name: str | None = None
    effective_permissions: list[str] = []
