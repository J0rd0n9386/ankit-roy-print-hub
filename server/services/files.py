"""Upload validation, image-to-PDF conversion, signed agent URLs, and post-print deletion."""

from __future__ import annotations

import hashlib
import hmac
import io
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pikepdf
from fastapi import HTTPException, UploadFile, status
from PIL import Image

from server.db import ServerDatabase, utc_now_iso

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB per file
ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}


@dataclass(frozen=True)
class StoredDocument:
    """Result of validating and storing an uploaded document as PDF."""

    storage_key: str
    original_filename: str
    content_type: str
    size_bytes: int
    page_count: int
    expires_at: str


def _detect_and_convert_to_pdf(raw: bytes, ext: str) -> bytes:
    if ext == ".pdf":
        if b"%PDF-" not in raw[:1024]:
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF")
        try:
            with pikepdf.open(io.BytesIO(raw)):
                pass
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Corrupt or password-protected PDF") from exc
        return raw

    if ext in {".jpg", ".jpeg", ".png"}:
        is_jpeg = raw.startswith(b"\xff\xd8\xff")
        is_png = raw.startswith(b"\x89PNG\r\n\x1a\n")
        if not (is_jpeg or is_png):
            raise HTTPException(status_code=400, detail="Uploaded image header does not match JPEG/PNG")
        try:
            with Image.open(io.BytesIO(raw)) as img:
                rgb = img.convert("RGB")
                out = io.BytesIO()
                rgb.save(out, format="PDF", resolution=150.0)
                return out.getvalue()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Failed to convert uploaded image to PDF") from exc

    raise HTTPException(status_code=400, detail="Unsupported file format")


def count_pdf_pages(pdf_bytes: bytes) -> int:
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        return len(pdf.pages)


async def store_uploaded_document(
    *,
    upload: UploadFile,
    upload_dir: Path,
    shop_id: int,
    ttl_minutes: int,
) -> StoredDocument:
    """Validate, convert (if image), count pages, and store under a random UUID key."""
    orig_name = Path((upload.filename or "document.pdf").replace("\\", "/")).name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{ext}'. Allowed: PDF, JPG, PNG",
        )

    raw = await upload.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 25 MB limit")

    pdf_bytes = _detect_and_convert_to_pdf(raw, ext)
    page_count = count_pdf_pages(pdf_bytes)

    storage_key = f"shop_{shop_id}/{uuid.uuid4().hex}.pdf"
    dest_path = (upload_dir / storage_key).resolve()
    if upload_dir.resolve() not in dest_path.parents:
        raise HTTPException(status_code=400, detail="Invalid storage path")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_bytes(pdf_bytes)

    expires_at = (datetime.now(UTC) + timedelta(minutes=ttl_minutes)).isoformat(timespec="seconds")
    pdf_display_name = orig_name if ext == ".pdf" else f"{Path(orig_name).stem}.pdf"
    return StoredDocument(
        storage_key=storage_key,
        original_filename=pdf_display_name,
        content_type="application/pdf",
        size_bytes=len(pdf_bytes),
        page_count=page_count,
        expires_at=expires_at,
    )


def sign_file_download(file_id: int, shop_id: int, secret_key: str, ttl_seconds: int = 300) -> tuple[int, str]:
    exp = int(time.time()) + ttl_seconds
    msg = f"{file_id}:{shop_id}:{exp}".encode()
    sig = hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return exp, sig


def verify_file_download(file_id: int, shop_id: int, exp: int, sig: str, secret_key: str) -> bool:
    if exp < int(time.time()):
        return False
    msg = f"{file_id}:{shop_id}:{exp}".encode()
    expected = hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def delete_order_files(db: ServerDatabase, upload_dir: Path, order_id: int) -> int:
    """Physically delete customer PDFs for a completed/cancelled order."""
    now = utc_now_iso()
    deleted = 0
    resolved_root = upload_dir.resolve()
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, storage_key FROM order_files WHERE order_id = ? AND deleted_at = ''",
            (order_id,),
        ).fetchall()
        for row in rows:
            fpath = (upload_dir / row["storage_key"]).resolve()
            if resolved_root in fpath.parents and fpath.is_file():
                try:
                    fpath.unlink()
                except OSError:
                    pass
            conn.execute("UPDATE order_files SET deleted_at = ? WHERE id = ?", (now, row["id"]))
            deleted += 1
    _prune_empty_dirs(upload_dir)
    return deleted


def _prune_empty_dirs(upload_dir: Path) -> None:
    if not upload_dir.is_dir():
        return
    for entry in upload_dir.iterdir():
        if entry.is_dir():
            try:
                entry.rmdir()
            except OSError:
                pass


def purge_expired_files(db: ServerDatabase, upload_dir: Path, *, ttl_minutes: int = 60) -> int:
    """Clean up expired order files and orphaned unsubmitted uploads past TTL."""
    now = utc_now_iso()
    deleted = 0
    resolved_root = upload_dir.resolve()
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, storage_key FROM order_files WHERE deleted_at = '' AND expires_at < ?",
            (now,),
        ).fetchall()
        for row in rows:
            fpath = (upload_dir / row["storage_key"]).resolve()
            if resolved_root in fpath.parents and fpath.is_file():
                try:
                    fpath.unlink()
                except OSError:
                    pass
            conn.execute("UPDATE order_files SET deleted_at = ? WHERE id = ?", (now, row["id"]))
            deleted += 1

        active_keys = {
            r["storage_key"]
            for r in conn.execute("SELECT storage_key FROM order_files WHERE deleted_at = ''").fetchall()
        }

    if upload_dir.is_dir():
        cutoff = time.time() - max(5, int(ttl_minutes)) * 60
        for candidate in list(upload_dir.rglob("*")):
            if not candidate.is_file():
                continue
            try:
                rel_key = candidate.relative_to(upload_dir).as_posix()
                if rel_key in active_keys:
                    continue
                if candidate.stat().st_mtime < cutoff:
                    candidate.unlink()
                    deleted += 1
            except OSError:
                pass

    _prune_empty_dirs(upload_dir)
    return deleted
