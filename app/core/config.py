from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

class Settings(BaseSettings):
    APP_NAME: str = "Liinke B2B"
    DEBUG: bool = True
    ADMIN_EMAIL: str

    # DATABASE SETTINGS 
    DATABASE_URI: str

    # JWT SETTINGS
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # EMAIL SETTINGS
    RESEND_API_KEY: str = ""
    RESEND_FROM_EMAIL: str = "onboarding@resend.dev"
    PASS_ENCRYPTION_KEY: str = ""
    FRONTEND_URL: str = "http://localhost:3000"

    # Cloudinary image storage (required for organization logo uploads)
    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""
    MAX_ORGANIZATION_LOGO_BYTES: int = 2 * 1024 * 1024

    # CORS SETTINGS
    CORS_ORIGINS: list[str] = ["*"]

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()