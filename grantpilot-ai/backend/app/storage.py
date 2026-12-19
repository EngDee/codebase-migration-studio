"""Private tenant-scoped document storage.

Backends:
- local — filesystem under GRANTPILOT_STORAGE_ROOT (default; tests)
- s3 — S3-compatible (AWS or MinIO) when GRANTPILOT_STORAGE_BACKEND=s3
"""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import Settings, get_settings

ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
}
MAX_BYTES = 10 * 1024 * 1024  # 10 MB


def _safe_filename(name: str) -> str:
    base = Path(name or "upload").name
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base)[:180]
    return base or "upload"


def _assert_key_in_org(organisation_id: str, storage_key: str) -> None:
    if not storage_key.startswith(f"{organisation_id}/") or ".." in storage_key.split("/"):
        raise HTTPException(status_code=403, detail="Access denied")


async def _read_validated_upload(file: UploadFile) -> tuple[bytes, str]:
    if file.content_type and file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Content type not allowed: {file.content_type}",
        )
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="File exceeds 10MB limit")
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="Empty file")
    return data, _safe_filename(file.filename or "upload")


@dataclass
class StoredObject:
    id: str
    filename: str
    content_type: str | None
    category: str
    size_bytes: int
    storage_key: str


@dataclass
class OpenedObject:
    """Bytes stream for download (works for local and S3)."""

    body: io.BytesIO
    content_type: str | None
    filename: str
    size_bytes: int


class StorageBackend(ABC):
    @abstractmethod
    def put_bytes(
        self,
        organisation_id: str,
        storage_key: str,
        data: bytes,
        content_type: str | None,
    ) -> None: ...

    @abstractmethod
    def get_bytes(self, organisation_id: str, storage_key: str) -> bytes: ...

    @abstractmethod
    def delete(self, organisation_id: str, storage_key: str) -> None: ...


class LocalStorageBackend(StorageBackend):
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, organisation_id: str, storage_key: str) -> Path:
        _assert_key_in_org(organisation_id, storage_key)
        path = (self.root / storage_key).resolve()
        org_root = (self.root / organisation_id).resolve()
        if not str(path).startswith(str(org_root)):
            raise HTTPException(status_code=403, detail="Access denied")
        return path

    def put_bytes(
        self,
        organisation_id: str,
        storage_key: str,
        data: bytes,
        content_type: str | None,
    ) -> None:
        path = self._resolve(organisation_id, storage_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get_bytes(self, organisation_id: str, storage_key: str) -> bytes:
        path = self._resolve(organisation_id, storage_key)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="File missing")
        return path.read_bytes()

    def delete(self, organisation_id: str, storage_key: str) -> None:
        path = self._resolve(organisation_id, storage_key)
        if path.is_file():
            path.unlink()


class S3StorageBackend(StorageBackend):
    def __init__(self, settings: Settings):
        try:
            import boto3
            from botocore.client import Config
        except ImportError as exc:
            raise RuntimeError("boto3 is required for S3 storage backend") from exc

        if not settings.GRANTPILOT_S3_ACCESS_KEY or not settings.GRANTPILOT_S3_SECRET_KEY:
            raise RuntimeError("S3 access key/secret required when GRANTPILOT_STORAGE_BACKEND=s3")

        self.bucket = settings.GRANTPILOT_S3_BUCKET
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.GRANTPILOT_S3_ENDPOINT or None,
            aws_access_key_id=settings.GRANTPILOT_S3_ACCESS_KEY,
            aws_secret_access_key=settings.GRANTPILOT_S3_SECRET_KEY,
            region_name=settings.GRANTPILOT_S3_REGION,
            config=Config(signature_version="s3v4"),
        )
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self.bucket)
        except Exception:
            try:
                self._client.create_bucket(Bucket=self.bucket)
            except Exception:
                # Bucket may already exist or policy may forbid create — put will surface errors
                pass

    def put_bytes(
        self,
        organisation_id: str,
        storage_key: str,
        data: bytes,
        content_type: str | None,
    ) -> None:
        _assert_key_in_org(organisation_id, storage_key)
        extra = {"ContentType": content_type} if content_type else {}
        self._client.put_object(Bucket=self.bucket, Key=storage_key, Body=data, **extra)

    def get_bytes(self, organisation_id: str, storage_key: str) -> bytes:
        _assert_key_in_org(organisation_id, storage_key)
        try:
            obj = self._client.get_object(Bucket=self.bucket, Key=storage_key)
        except Exception as exc:
            raise HTTPException(status_code=404, detail="File missing") from exc
        return obj["Body"].read()

    def delete(self, organisation_id: str, storage_key: str) -> None:
        _assert_key_in_org(organisation_id, storage_key)
        try:
            self._client.delete_object(Bucket=self.bucket, Key=storage_key)
        except Exception:
            pass


@lru_cache
def get_backend() -> StorageBackend:
    settings = get_settings()
    backend = (settings.GRANTPILOT_STORAGE_BACKEND or "local").lower()
    if backend == "s3":
        return S3StorageBackend(settings)
    return LocalStorageBackend(settings.GRANTPILOT_STORAGE_ROOT)


async def save_upload(
    organisation_id: str,
    file: UploadFile,
    category: str = "other",
) -> dict:
    data, safe = await _read_validated_upload(file)
    doc_id = str(uuid.uuid4())
    storage_key = f"{organisation_id}/{doc_id}_{safe}"
    get_backend().put_bytes(organisation_id, storage_key, data, file.content_type)
    content_hash = hashlib.sha256(data).hexdigest()
    return {
        "id": doc_id,
        "filename": safe,
        "content_type": file.content_type,
        "category": category or "other",
        "size_bytes": len(data),
        "storage_key": storage_key,
        "content_hash": content_hash,
    }


def open_download(
    organisation_id: str,
    storage_key: str,
    filename: str,
    content_type: str | None,
) -> OpenedObject:
    data = get_backend().get_bytes(organisation_id, storage_key)
    return OpenedObject(
        body=io.BytesIO(data),
        content_type=content_type,
        filename=filename,
        size_bytes=len(data),
    )


# Backward-compatible name used by older call sites
def resolve_storage_path(organisation_id: str, storage_key: str) -> Path:
    """Local-only helper; prefer open_download for backend-agnostic downloads."""
    backend = get_backend()
    if not isinstance(backend, LocalStorageBackend):
        raise HTTPException(status_code=500, detail="resolve_storage_path is local-only")
    return backend._resolve(organisation_id, storage_key)
