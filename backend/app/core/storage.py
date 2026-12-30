"""Files live in a private bucket and are only ever served through the API, after a permission check."""

import hashlib
import io
import uuid
import zipfile
from datetime import date
from typing import Any, BinaryIO

from fastapi import UploadFile
from minio import Minio
from minio.error import S3Error
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, invalid
from app.modules.tenancy.models import FileObject

client = Minio(settings.s3_endpoint, access_key=settings.s3_access_key,
               secret_key=settings.s3_secret_key.get_secret_value(), secure=False)

# extension: (mime, family)
ALLOWED = {
    "pdf": ("application/pdf", "document"), "png": ("image/png", "image"), "jpg": ("image/jpeg", "image"),
    "jpeg": ("image/jpeg", "image"), "webp": ("image/webp", "image"), "gif": ("image/gif", "image"),
    "mp4": ("video/mp4", "video"), "webm": ("video/webm", "video"), "mp3": ("audio/mpeg", "audio"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "document"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "document"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "document"),
    "txt": ("text/plain", "document"), "csv": ("text/csv", "document"),
}
INLINE = {"application/pdf", "image/png", "image/jpeg", "image/webp", "image/gif", "video/mp4", "video/webm", "audio/mpeg"}


def ensure_bucket() -> None:
    if not client.bucket_exists(settings.s3_bucket):
        client.make_bucket(settings.s3_bucket)


def _matches(extension: str, head: bytes, stream: BinaryIO) -> bool:
    """The content must be what the extension claims, so a renamed script is refused."""
    if extension == "pdf":
        return head.startswith(b"%PDF-")
    if extension == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if extension in ("jpg", "jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if extension == "gif":
        return head[:6] in (b"GIF87a", b"GIF89a")
    if extension == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if extension == "mp4":
        return head[4:8] == b"ftyp"
    if extension == "webm":
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if extension == "mp3":
        return head.startswith(b"ID3") or (head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
    if extension in ("docx", "xlsx", "pptx"):
        try:
            with zipfile.ZipFile(stream) as archive:
                names = archive.namelist()
        except zipfile.BadZipFile:
            return False
        folder = {"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}[extension]
        return "[Content_Types].xml" in names and any(n.startswith(folder) for n in names) \
            and not any(n.lower().endswith("vbaproject.bin") for n in names)
    return b"\x00" not in head  # txt, csv


def store_upload(db: Session, upload: UploadFile, kind: str, user_id: uuid.UUID | None) -> FileObject:
    name = (upload.filename or "file").replace("\\", "/").rsplit("/", 1)[-1][-180:]
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in ALLOWED:
        raise invalid("This file type is not allowed.", file=f"Use one of: {', '.join(sorted(ALLOWED))}.")
    mime, family = ALLOWED[extension]
    limit = (settings.max_video_mb if family in ("video", "audio") else settings.max_upload_mb) * 1024 * 1024
    stream, digest, size = upload.file, hashlib.sha256(), 0
    while chunk := stream.read(1024 * 1024):
        size += len(chunk)
        if size > limit:
            raise invalid(f"The file is larger than {limit // 1048576} MB.", file="Too large.")
        digest.update(chunk)
    if size == 0:
        raise invalid("The file is empty.", file="Empty file.")
    stream.seek(0)
    head = stream.read(4096)
    stream.seek(0)
    if not _matches(extension, head, stream):
        raise invalid("The file's content does not match its type.", file="The file looks damaged or renamed.")
    stream.seek(0)
    check_quota(db, size)
    return _save(db, stream, size, digest.hexdigest(), name, mime, kind, user_id)


def store_bytes(db: Session, content: bytes, name: str, mime: str, kind: str = "generated",
                user_id: uuid.UUID | None = None) -> FileObject:
    return _save(db, io.BytesIO(content), len(content), hashlib.sha256(content).hexdigest(), name, mime, kind, user_id)


def _save(db: Session, stream: Any, size: int, sha: str, name: str, mime: str, kind: str, user_id: uuid.UUID | None) -> FileObject:
    key = f"{db.info['tenant_id']}/{date.today():%Y/%m}/{uuid.uuid4().hex}"
    try:
        client.put_object(settings.s3_bucket, key, stream, size, content_type=mime)
    except S3Error as exc:
        raise AppError(503, "storage_unavailable", "File storage is not responding. Try again shortly.") from exc
    record = FileObject(key=key, name=name, mime=mime, size=size, sha256=sha, kind=kind, uploaded_by=user_id)
    db.add(record)
    db.flush()
    return record


def used_bytes(db: Session) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(FileObject.size), 0))) or 0)


def check_quota(db: Session, extra: int) -> None:
    from app.modules.platform.service import current_plan

    plan = current_plan(db)
    if plan and plan.storage_mb is not None and used_bytes(db) + extra > plan.storage_mb * 1024 * 1024:
        raise AppError(402, "limit_reached", f"Your {plan.name} plan includes {plan.storage_mb // 1024} GB of storage. "
                                             "Remove files or upgrade the plan.")


def read(key: str) -> bytes:
    response = client.get_object(settings.s3_bucket, key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def stream(key: str, offset: int = 0, length: int = 0) -> Any:
    response = client.get_object(settings.s3_bucket, key, offset=offset, length=length)
    try:
        yield from response.stream(256 * 1024)
    finally:
        response.close()
        response.release_conn()


def remove(key: str) -> None:
    client.remove_object(settings.s3_bucket, key)
