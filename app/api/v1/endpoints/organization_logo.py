from io import BytesIO
from typing import Annotated

import cloudinary
import cloudinary.uploader
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from PIL import Image, UnidentifiedImageError

from app.core.config import settings
from app.core.dependencies import (
    get_current_organization,
    require_permission,
)
from app.database.session import SessionDep
from app.models.organization import Organization, OrganizationResponse

router = APIRouter()

ALLOWED_IMAGE_FORMATS = {"PNG", "JPEG", "WEBP"}
ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp"}


def _cloudinary_configured() -> None:
    if not all((settings.CLOUDINARY_CLOUD_NAME, settings.CLOUDINARY_API_KEY, settings.CLOUDINARY_API_SECRET)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Image storage is not configured. Contact your administrator.",
        )
    cloudinary.config(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        secure=True,
    )


def _validate_image(contents: bytes, content_type: str | None) -> str:
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Upload a PNG, JPG or WebP image.",
        )

    try:
        with Image.open(BytesIO(contents)) as image:
            image_format = (image.format or "").upper()
            if image_format not in ALLOWED_IMAGE_FORMATS:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail="The uploaded file is not a supported image.",
                )
            if image.width > 6000 or image.height > 6000 or image.width * image.height > 20_000_000:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The image dimensions are too large. Please use an image under 20 megapixels.",
                )
            image.verify()
            return image_format
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="The uploaded file is not a valid image.",
        ) from None


@router.post("/me/logo", response_model=OrganizationResponse, tags=["organizations"])
async def upload_organization_logo(
    file: Annotated[UploadFile, File(...)],
    db: SessionDep,
    organization: Annotated[Organization, Depends(get_current_organization)],
    _: Annotated[None, Depends(require_permission("manage_organization"))],
):
    """Upload or replace the active organization's logo."""
    max_bytes = settings.MAX_ORGANIZATION_LOGO_BYTES
    contents = await file.read(max_bytes + 1)
    await file.close()

    if not contents:
        raise HTTPException(status_code=400, detail="Choose an image to upload.")
    if len(contents) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Logo must be {max_bytes // (1024 * 1024)} MB or smaller.",
        )

    _validate_image(contents, file.content_type)
    _cloudinary_configured()

    public_id = f"organizations/{organization.id}/logo"
    try:
        result = cloudinary.uploader.upload(
            contents,
            public_id=public_id,
            overwrite=True,
            invalidate=True,
            resource_type="image",
            transformation=[{"width": 600, "height": 600, "crop": "limit", "quality": "auto", "fetch_format": "auto"}],
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not store the logo. Please try again.",
        ) from None

    secure_url = result.get("secure_url")
    if not secure_url:
        raise HTTPException(status_code=502, detail="Image storage did not return a logo URL.")

    organization.logo_url = secure_url
    db.add(organization)
    db.commit()
    db.refresh(organization)
    return organization


@router.delete("/me/logo", response_model=OrganizationResponse, tags=["organizations"])
def delete_organization_logo(
    db: SessionDep,
    organization: Annotated[Organization, Depends(get_current_organization)],
    _: Annotated[None, Depends(require_permission("manage_organization"))],
):
    """Remove the active organization's logo."""
    _cloudinary_configured()
    try:
        cloudinary.uploader.destroy(
            f"organizations/{organization.id}/logo",
            resource_type="image",
            invalidate=True,
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not remove the logo from image storage. Please try again.",
        ) from None

    organization.logo_url = None
    db.add(organization)
    db.commit()
    db.refresh(organization)
    return organization
