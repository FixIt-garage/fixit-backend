"""Where uploaded files are kept: local disk (dev) or an S3-compatible bucket.

Both storages have the same methods, so the rest of the code does not care which one is used.
Files are always served through the API, which checks access for private chat photos.
"""

from functools import lru_cache
from pathlib import Path
from typing import Protocol

import boto3
from botocore.exceptions import ClientError

from app.config import settings


class Storage(Protocol):
    def save(self, path: str, data: bytes, content_type: str) -> None: ...

    def read(self, path: str) -> bytes:
        """Return the file content. Raises FileNotFoundError if there is no such file."""
        ...

    def delete(self, path: str) -> None: ...


class LocalStorage:
    """Saves files under MEDIA_ROOT on the server's disk."""

    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()

    def local_path(self, path: str) -> Path:
        """Absolute path of a stored file. Refuses paths that point outside the root."""
        target = (self.root / path).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError(f"Path is outside the media root: {path}")
        return target

    def save(self, path: str, data: bytes, content_type: str) -> None:
        target = self.local_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read(self, path: str) -> bytes:
        return self.local_path(path).read_bytes()

    def delete(self, path: str) -> None:
        self.local_path(path).unlink(missing_ok=True)


class S3Storage:
    """Saves files as objects in an S3-compatible bucket. The bucket stays private."""

    def __init__(
        self,
        bucket: str,
        *,
        endpoint_url: str | None,
        region: str,
        access_key_id: str | None,
        secret_access_key: str | None,
    ) -> None:
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url or None,
            region_name=region,
            aws_access_key_id=access_key_id,
            aws_secret_access_key=secret_access_key,
        )

    def save(self, path: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=path, Body=data, ContentType=content_type)

    def read(self, path: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=path)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in ("NoSuchKey", "404"):
                raise FileNotFoundError(path) from exc
            raise
        return response["Body"].read()

    def delete(self, path: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=path)


@lru_cache
def _s3_storage(
    bucket: str,
    endpoint_url: str | None,
    region: str,
    access_key_id: str | None,
    secret_access_key: str | None,
) -> S3Storage:
    # One client per configuration: creating a boto3 client on every request is slow.
    return S3Storage(
        bucket,
        endpoint_url=endpoint_url,
        region=region,
        access_key_id=access_key_id,
        secret_access_key=secret_access_key,
    )


def get_storage() -> Storage:
    if settings.storage_backend == "s3":
        return _s3_storage(
            settings.s3_bucket,
            settings.s3_endpoint_url,
            settings.s3_region,
            settings.s3_access_key_id,
            settings.s3_secret_access_key,
        )
    return LocalStorage(settings.media_root)