"""Private file storage: the local filesystem, or an S3-compatible bucket when S3_BUCKET is set."""

import hashlib
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage


def private_storage() -> Storage:
    if not settings.S3_BUCKET:
        return FileSystemStorage(location=settings.PRIVATE_STORAGE_ROOT, base_url=None)
    from storages.backends.s3 import S3Storage

    # Credentials come from the usual AWS_* variables or the host's role, never from the database.
    return S3Storage(
        bucket_name=settings.S3_BUCKET,
        endpoint_url=settings.S3_ENDPOINT_URL or None,
        region_name=settings.S3_REGION or None,
        default_acl=None,
        file_overwrite=False,
        object_parameters={"ServerSideEncryption": "AES256"} if settings.S3_ENCRYPT else {},
    )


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


@contextmanager
def local_copies(files: list[tuple[str, str]]) -> Iterator[list[str]]:
    """Temporary local copies of (stored path, file name) pairs, for the browser upload.

    The name is what the receiving site sees, so it is the document's own name, not the random storage name.
    """
    with tempfile.TemporaryDirectory() as folder:
        copies = []
        for index, (path, name) in enumerate(files):
            target = Path(folder) / str(index) / Path(name).name
            target.parent.mkdir()
            target.write_bytes(read_private(path))
            copies.append(str(target))
        yield copies
