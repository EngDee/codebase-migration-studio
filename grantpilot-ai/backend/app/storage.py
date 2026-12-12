"""Private tenant-scoped document storage (local filesystem; S3-ready layout)."""
from pathlib import Path
import re
import uuid
from fastapi import HTTPException, UploadFile
from app.config import get_settings

settings = get_settings()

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


def org_storage_dir(organisation_id: str) -> Path:
    root = Path(settings.GRANTPILOT_STORAGE_ROOT).resolve()
    path = (root / organisation_id).resolve()
    if not str(path).startswith(str(root)):
        raise HTTPException(status_code=400, detail="Invalid storage path")
    path.mkdir(parents=True, exist_ok=True)
    return path


async def save_upload(organisation_id: str, file: UploadFile, category: str = "other") -> dict:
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

    doc_id = str(uuid.uuid4())
    safe = _safe_filename(file.filename or "upload")
    storage_key = f"{organisation_id}/{doc_id}_{safe}"
    dest = org_storage_dir(organisation_id) / f"{doc_id}_{safe}"
    dest.write_bytes(data)

    return {
        "id": doc_id,
        "filename": safe,
        "content_type": file.content_type,
        "category": category or "other",
        "size_bytes": len(data),
        "storage_key": storage_key,
    }


def resolve_storage_path(organisation_id: str, storage_key: str) -> Path:
    root = Path(settings.GRANTPILOT_STORAGE_ROOT).resolve()
    path = (root / storage_key).resolve()
    if not str(path).startswith(str(root / organisation_id)):
        raise HTTPException(status_code=403, detail="Access denied")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File missing")
    return path
