import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from sqlmodel import select

from app.core.permissions import PERMISSION_LABELS, ROLE_DEFAULTS, effective_permissions
from app.core.dependencies import (
    require_permission,
    get_current_user,
    get_current_organization,
    get_current_membership,
    require_organization_admin,
    require_organization_owner,
)
from app.database.session import SessionDep
from app.models.user import User
from app.models.organization import (
    Organization,
    OrganizationCreate,
    OrganizationUpdate,
    OrganizationResponse,
)
from app.models.organizationMembership import (
    MembershipStatus,
    OrganizationMembership,
    OrganizationRole,
    OrganizationMembershipAdminCreate,
    OrganizationMembershipRoleUpdate,
    OrganizationMembershipPermissionsUpdate,
    OrganizationMembershipResponse,
)

from app.models.organizationSchemas import (
    CurrentOrganizationResponse,
    OrganizationMembershipWithOrganization,
    OrganizationTeamMemberResponse,
)

router = APIRouter()


@router.get("/slug-available", tags=["organizations"])
def check_organization_slug_availability(
    db: SessionDep,
    _: Annotated[User, Depends(get_current_user)],
    slug: str = Query(..., min_length=3, max_length=100),
):
    """Check whether a workspace slug is available without exposing org data."""
    normalized_slug = slug.strip().lower()

    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", normalized_slug):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Use lowercase letters, numbers, and single hyphens between words.",
        )

    existing = db.exec(
        select(Organization.id).where(func.lower(Organization.slug) == normalized_slug)
    ).first()

    return {"available": existing is None, "slug": normalized_slug}


# 1. Create an organization and assign its creator as owner.
@router.post(
    "/",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_organization(
    org_data: OrganizationCreate,
    db: SessionDep,
    current_user: Annotated[User, Depends(get_current_user)],
):
    # A user may own one organization and be a member of any number of
    # other organizations. The per-organization unique constraint on
    # (user_id, organization_id) prevents duplicate memberships without
    # imposing a global one-organization-per-user restriction.

    normalized_slug = org_data.slug.strip().lower()
    if not 3 <= len(normalized_slug) <= 100 or not re.fullmatch(
        r"[a-z0-9]+(?:-[a-z0-9]+)*", normalized_slug
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Use a workspace URL with 3–100 lowercase letters, numbers, and single hyphens between words.",
        )

    existing_slug = db.exec(
        select(Organization.id).where(
            func.lower(Organization.slug) == normalized_slug
        )
    ).first()
    if existing_slug is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "SLUG_TAKEN",
                "message": "This workspace URL is already in use.",
            },
        )

    organization = Organization(
        name=org_data.name,
        slug=normalized_slug,
        category=org_data.category,
        website_url=org_data.website_url,
        logo_url=org_data.logo_url,
        timezone=org_data.timezone,
        is_active=True,
    )

    try:
        db.add(organization)
        db.flush()

        membership = OrganizationMembership(
            user_id=current_user.id,
            organization_id=organization.id,
            role=OrganizationRole.OWNER,
        )

        db.add(membership)
        db.commit()
        db.refresh(organization)

        return organization

    except IntegrityError:
        db.rollback()

        # The availability check is advisory; the unique database constraint
        # remains authoritative if another request claims the slug meanwhile.
        slug_exists = db.exec(
            select(Organization.id).where(
                func.lower(Organization.slug) == normalized_slug
            )
        ).first()

        if slug_exists is not None:
            detail = {
                "code": "SLUG_TAKEN",
                "message": "This workspace URL is no longer available.",
            }
        else:
            detail = {
                "code": "ORGANIZATION_CONFLICT",
                "message": "Could not create organization. Check for duplicate organization details.",
            }

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
        ) from None

 
# 2. Retrieve the current organization.
@router.get("/me", response_model=CurrentOrganizationResponse)
def read_current_organization(
    organization: Annotated[
        Organization, Depends(get_current_organization)
    ],
    membership: Annotated[
        OrganizationMembership, Depends(get_current_membership)
    ],
):
    return {
        "organization": organization,
        "membership": {
            **membership.model_dump(),
            "effective_permissions": sorted(effective_permissions(membership)),
        },
    }


# 3. Update organization details.
@router.patch("/me", response_model=OrganizationResponse)
def update_organization(
    org_data: OrganizationUpdate,
    db: SessionDep,
    organization: Annotated[
        Organization, Depends(get_current_organization)
    ],
    _: Annotated[None, Depends(require_permission("manage_organization"))],
):
    # Do not allow organization deactivation through this endpoint.
    update_data = org_data.model_dump(
        exclude_unset=True,
        exclude={"is_active"},
    )

    for field, value in update_data.items():
        setattr(organization, field, value)

    try:
        db.add(organization)
        db.commit()
        db.refresh(organization)
        return organization

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Organization update conflicts with existing data.",
        ) from None
# get all memberships for a user
@router.get(
    "/me/memberships",
    response_model=list[OrganizationMembershipWithOrganization],
)
def get_user_memberships(
    db: SessionDep,
    current_user: Annotated[User, Depends(get_current_user)],
):
    statement = (
        select(OrganizationMembership)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.user_id == current_user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            Organization.is_active.is_(True),
        )
        .options(
            selectinload(OrganizationMembership.organization)
        )
    )

    return db.exec(statement).all()

# 4. List current organization members.
@router.get(
    "/me/members",
    response_model=list[OrganizationTeamMemberResponse],
)
def list_members(
    db: SessionDep,
    organization: Annotated[
        Organization, Depends(get_current_organization)
    ],
    membership: Annotated[
        OrganizationMembership, Depends(get_current_membership)
    ],
):
    statement = (
        select(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.organization_id == organization.id)
        .order_by(OrganizationMembership.created_at.asc())
    )
    rows = db.exec(statement).all()
    return [
        {
            **membership.model_dump(),
            "email": user.email,
            "full_name": user.full_name,
            "effective_permissions": sorted(effective_permissions(membership)),
        }
        for membership, user in rows
    ]


# 5. Add a member to the current organization.
@router.post(
    "/me/members",
    response_model=OrganizationMembershipResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_member(
    membership_data: OrganizationMembershipAdminCreate,
    db: SessionDep,
    organization: Annotated[
        Organization, Depends(get_current_organization)
    ],
    current_membership: Annotated[
        OrganizationMembership, Depends(get_current_membership)
    ],
    _: Annotated[None, Depends(require_organization_owner)],
):
    if membership_data.role == OrganizationRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use the ownership-transfer workflow to assign an owner.",
        )

    if (
        membership_data.role == OrganizationRole.ADMIN
        and current_membership.role != OrganizationRole.OWNER
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the organization owner can assign admin privileges.",
        )

    user = db.get(User, membership_data.user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    existing = db.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.organization_id == organization.id,
        )
    ).first()

    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this organization",
        )

    # Use an invitation workflow instead if membership requires approval.
    new_membership = OrganizationMembership(
        user_id=user.id,
        organization_id=organization.id,
        role=membership_data.role,
    )

    db.add(new_membership)

    try:
        db.commit()
        db.refresh(new_membership)
        return new_membership

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Membership already exists or conflicts with database constraints.",
        ) from None


# 6. Remove a member.
@router.delete(
    "/me/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_member(
    user_id: int,
    db: SessionDep,
    organization: Annotated[
        Organization, Depends(get_current_organization)
    ],
    current_membership: Annotated[
        OrganizationMembership, Depends(get_current_membership)
    ],
    _: Annotated[None, Depends(require_organization_owner)],
):
    target = db.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.organization_id == organization.id,
        )
    ).first()

    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Member not found",
        )

    if target.role == OrganizationRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transfer ownership before removing the owner.",
        )

    if (
        target.role == OrganizationRole.ADMIN
        and current_membership.role != OrganizationRole.OWNER
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner can remove another admin.",
        )

    db.delete(target)
    db.commit()
    return None


# 7. Update a member's role.
@router.patch(
    "/me/members/{user_id}/role",
    response_model=OrganizationMembershipResponse,
)
def update_member_role(
    user_id: int,
    data: OrganizationMembershipRoleUpdate,
    db: SessionDep,
    organization: Annotated[
        Organization, Depends(get_current_organization)
    ],
    current_membership: Annotated[
        OrganizationMembership, Depends(get_current_membership)
    ],
    _: Annotated[None, Depends(require_organization_owner)],
):
    target = db.exec(
        select(OrganizationMembership).where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.organization_id == organization.id,
        )
    ).first()

    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Member not found",
        )

    if (
        target.role == OrganizationRole.OWNER
        or data.role == OrganizationRole.OWNER
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Use the ownership-transfer workflow to change ownership.",
        )

    if (
        data.role == OrganizationRole.ADMIN
        and current_membership.role != OrganizationRole.OWNER
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner can assign admin privileges.",
        )

    if (
        target.role == OrganizationRole.ADMIN
        and current_membership.role != OrganizationRole.OWNER
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner can modify another admin's role.",
        )

    target.role = data.role
    db.add(target)
    db.commit()
    db.refresh(target)

    return target


@router.get("/me/permissions", tags=["organizations"])
def get_permission_catalog():
    return {"permissions": [{"key": key, "label": label} for key, label in PERMISSION_LABELS.items()], "role_defaults": {role.value: permissions for role, permissions in ROLE_DEFAULTS.items()}}


@router.patch("/me/members/{user_id}/permissions", response_model=OrganizationMembershipResponse, tags=["organizations"])
def update_member_permissions(
    user_id: int,
    data: OrganizationMembershipPermissionsUpdate,
    db: SessionDep,
    organization: Annotated[Organization, Depends(get_current_organization)],
    _: Annotated[None, Depends(require_organization_owner)],
):
    unknown = sorted(set(data.permissions) - set(PERMISSION_LABELS))
    if unknown:
        raise HTTPException(status_code=422, detail={"message": "Unknown permissions.", "permissions": unknown})
    target = db.exec(select(OrganizationMembership).where(
        OrganizationMembership.user_id == user_id,
        OrganizationMembership.organization_id == organization.id,
    )).first()
    if target is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if target.role == OrganizationRole.OWNER:
        raise HTTPException(status_code=409, detail="Owner permissions cannot be customized.")
    target.permissions = sorted(set(data.permissions))
    db.add(target)
    db.commit()
    db.refresh(target)
    return target
