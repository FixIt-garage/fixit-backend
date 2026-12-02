from typing import Literal, Self

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "FixIt API"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/fixit"
    cors_origins: list[str] = ["http://localhost:8081"]
    jwt_algorithm: str = "HS256"
    jwt_secret_key: str
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30

    # Uploads (FIX-32): "local" keeps files on disk (dev), "s3" in an S3-compatible bucket.
    storage_backend: Literal["local", "s3"] = "local"
    media_root: str = "media"
    media_url: str = "/media"
    max_upload_size_mb: int = 5
    # Width x height limit, checked before the image is decoded into memory.
    max_image_pixels: int = 40_000_000
    avatar_size_px: int = 512

    # S3-compatible storage (AWS S3, Cloudflare R2, MinIO...), used when STORAGE_BACKEND=s3.
    s3_bucket: str = ""
    # Leave empty for AWS; set for other providers, e.g. http://localhost:9000 for MinIO.
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret_key(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("JWT_SECRET_KEY must not be empty")
        return value.strip()

    @model_validator(mode="after")
    def check_s3_settings(self) -> Self:
        if self.storage_backend == "s3" and not self.s3_bucket.strip():
            raise ValueError("S3_BUCKET is required when STORAGE_BACKEND=s3")
        return self


settings = Settings()