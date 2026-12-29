"""Private file storage. Local filesystem today; swap this object for an S3-compatible storage later."""

import hashlib
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage


def private_storage() -> FileSystemStorage:
    return FileSystemStorage(location=settings.PRIVATE_STORAGE_ROOT, base_url=None)


def save_private(folder: str, extension: str, data: bytes) -> tuple[str, str]:
    """Store bytes under a random name. Returns (relative_path, sha256)."""
    name = private_storage().save(f"{folder}/{uuid.uuid4().hex}.{extension}", ContentFile(data))
    return name, hashlib.sha256(data).hexdigest()


def read_private(path: str) -> bytes:
    with private_storage().open(path, "rb") as handle:
        return handle.read()


def delete_private(path: str) -> None:
    if path:
        private_storage().delete(path)
