"""SHA-256 verified auto-update client for Ankit Roy Print Agent."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

import requests
from packaging.version import Version

from agent import APP_VERSION

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UpdateCheckResult:
    """Result of checking server manifest for an agent release."""

    update_available: bool
    current_version: str
    latest_version: str
    download_url: str = ""
    sha256: str = ""
    release_notes: str = ""
    error: str = ""


def check_for_update(server_url: str, current_version: str = APP_VERSION, timeout: int = 8) -> UpdateCheckResult:
    """Query `/api/agent/version` and compare semantic versions."""
    try:
        resp = requests.get(f"{server_url.rstrip('/')}/api/agent/version", timeout=timeout)
        if resp.status_code != 200:
            return UpdateCheckResult(
                update_available=False,
                current_version=current_version,
                latest_version=current_version,
                error=f"Server returned HTTP {resp.status_code}",
            )
        data = resp.json()
        latest = str(data.get("version") or current_version).strip()
        dl_url = str(data.get("downloadUrl") or "").strip()
        sha = str(data.get("sha256") or "").strip().lower()
        notes = str(data.get("notes") or "")
        is_newer = Version(latest) > Version(current_version) and bool(dl_url) and len(sha) == 64
        return UpdateCheckResult(
            update_available=is_newer,
            current_version=current_version,
            latest_version=latest,
            download_url=dl_url,
            sha256=sha,
            release_notes=notes,
        )
    except Exception as exc:
        logger.debug("Update check skipped: %s", exc)
        return UpdateCheckResult(
            update_available=False,
            current_version=current_version,
            latest_version=current_version,
            error=str(exc),
        )


def download_and_verify_update(
    download_url: str,
    expected_sha256: str,
    dest_path: Path,
    timeout: int = 60,
) -> Path:
    """Download update payload and verify exact SHA-256 digest before returning path."""
    expected = expected_sha256.strip().lower()
    if len(expected) != 64:
        raise ValueError("Invalid SHA-256 digest in update manifest")

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
    digest = hashlib.sha256()

    with requests.get(download_url, stream=True, timeout=timeout) as resp:
        if resp.status_code != 200:
            raise RuntimeError(f"Update download failed with HTTP {resp.status_code}")
        with tmp_path.open("wb") as handle:
            for chunk in resp.iter_content(chunk_size=65536):
                if chunk:
                    handle.write(chunk)
                    digest.update(chunk)

    actual = digest.hexdigest().lower()
    if actual != expected:
        tmp_path.unlink(missing_ok=True)
        raise ValueError(f"SHA-256 mismatch: expected {expected}, got {actual}")

    tmp_path.replace(dest_path)
    return dest_path
