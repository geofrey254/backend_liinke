# Organization logo uploads

Liinke stores organization logos in Cloudinary and stores only the resulting HTTPS URL in `organizations.logo_url`.

## 1. Configure Cloudinary

1. Create a Cloudinary account at https://cloudinary.com/.
2. Open the Cloudinary Console and copy the cloud name, API key and API secret.
3. Add these values to the backend `.env` file (do not commit `.env`):

```env
CLOUDINARY_CLOUD_NAME=your-cloud-name
CLOUDINARY_API_KEY=your-api-key
CLOUDINARY_API_SECRET=your-api-secret
MAX_ORGANIZATION_LOGO_BYTES=2097152
```

4. Install dependencies:

```bash
pip install -r requirements.txt
```

Restart FastAPI after changing environment variables.

## 2. API

Both endpoints use the authenticated user's active organization, resolved through the `X-Organization-Slug` header and existing membership dependencies.

- `POST /api/v1/me/logo` — multipart form field named `file`; organization owner/admin only.
- `DELETE /api/v1/me/logo` — removes the active organization's logo; organization owner/admin only.

Supported formats: PNG, JPEG and WebP. Maximum size defaults to 2 MiB. The backend checks the actual image contents with Pillow, not only the filename or browser-provided MIME type. SVG is intentionally not accepted because it can contain active content.

The Cloudinary public ID is deterministic per organization (`organizations/{organization_id}/logo`), so replacing a logo overwrites the existing asset rather than accumulating old copies. The database stores the returned `secure_url` in `logo_url`.

## 3. Frontend flow

During onboarding, the organization is created first. The Next.js server route sets the active-organization cookie. The logo is then sent as `FormData` to `/api/organization/logo`; the Next.js route forwards the user's bearer token and active organization header to FastAPI. Do not set the multipart `Content-Type` manually; the browser must add its boundary.

## 4. Production notes

- Keep the Cloudinary API secret only in the backend environment; never expose it through `NEXT_PUBLIC_*` variables.
- Restrict Cloudinary credentials and rotate them if exposed.
- Configure a Cloudinary upload preset or account-level restrictions if your Cloudinary plan/policy requires them; this implementation uses authenticated server-side uploads.
- For production, set environment variables through your deployment platform's secret manager.
