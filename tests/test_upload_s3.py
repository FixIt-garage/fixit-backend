"""Uploads with STORAGE_BACKEND=s3. The bucket is faked by moto, so no real S3 is needed."""

from collections.abc import Iterator

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from pydantic import ValidationError

from app.config import Settings, settings
from app.models.upload import Upload
from app.services import storage as storage_module
from tests.test_chats import accepted_chat
from tests.test_uploads import auth_headers, image_bytes, upload

BUCKET = "fixit-test-uploads"


@pytest.fixture(autouse=True)
def s3_bucket(monkeypatch: pytest.MonkeyPatch) -> Iterator:
    monkeypatch.setattr(settings, "storage_backend", "s3")
    monkeypatch.setattr(settings, "s3_bucket", BUCKET)
    monkeypatch.setattr(settings, "s3_endpoint_url", None)
    monkeypatch.setattr(settings, "s3_region", "us-east-1")
    monkeypatch.setattr(settings, "s3_access_key_id", "test")
    monkeypatch.setattr(settings, "s3_secret_access_key", "test")
    storage_module._s3_storage.cache_clear()
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        yield client
    storage_module._s3_storage.cache_clear()


def stored_path(test_session_factory, upload_id: int) -> str:
    with test_session_factory() as db:
        return db.get(Upload, upload_id).path


def test_chat_photo_is_stored_in_bucket_and_served_to_participants(
    client: TestClient, test_session_factory, s3_bucket
) -> None:
    owner, master, outsider, _, conversation_id = accepted_chat(client, test_session_factory)
    photo = upload(client, owner.headers, "chat", image_bytes("JPEG")).json()
    sent = client.post(
        f"/conversations/{conversation_id}/messages",
        headers=owner.headers,
        json={"photo_url": photo["url"]},
    )
    assert sent.status_code == 201, sent.text

    key = stored_path(test_session_factory, photo["id"])
    stored = s3_bucket.get_object(Bucket=BUCKET, Key=key)
    assert stored["ContentType"] == "image/jpeg"
    body = stored["Body"].read()

    response = client.get(photo["url"], headers=master.headers)
    assert response.status_code == 200
    assert response.content == body
    assert response.headers["cache-control"] == "no-store"
    assert client.get(photo["url"], headers=outsider.headers).status_code == 404


def test_avatar_is_served_from_bucket(client: TestClient, s3_bucket) -> None:
    headers = auth_headers(client)

    url = upload(client, headers, "avatar", image_bytes("JPEG", (1200, 800))).json()["url"]
    assert "/media/avatars/" in url

    response = client.get(url)
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    key = "avatars/" + url.rsplit("/", 1)[1]
    assert s3_bucket.get_object(Bucket=BUCKET, Key=key)["Body"].read() == response.content


def test_missing_object_is_404(client: TestClient) -> None:
    assert client.get("/media/avatars/" + "0" * 32 + ".jpg").status_code == 404


def test_rejected_file_is_not_stored(client: TestClient, s3_bucket) -> None:
    response = upload(client, auth_headers(client), "chat", b"not an image")

    assert response.status_code == 415
    assert s3_bucket.list_objects_v2(Bucket=BUCKET)["KeyCount"] == 0


def test_s3_backend_requires_bucket() -> None:
    with pytest.raises(ValidationError, match="S3_BUCKET"):
        Settings(jwt_secret_key="x", storage_backend="s3", s3_bucket="")