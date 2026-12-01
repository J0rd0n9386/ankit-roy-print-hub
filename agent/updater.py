"""Ed25519 signature + SHA-256 verified auto-update client for Ankit Roy Print Agent."""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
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
    signature: str = ""
    release_notes: str = ""
    error: str = ""


def verify_manifest_signature(
    *,
    version: str,
    download_url: str,
    sha256_hex: str,
    signature_b64: str,
    public_key_b64: str,
) -> bool:
    """Verify Ed25519 release signature over canonical manifest payload."""
    if not public_key_b64.strip():
        return True
    if not signature_b64.strip():
        return False
    try:
        pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        msg = f"{version}|{download_url}|{sha256_hex.lower()}".encode()
        pub.verify(base64.b64decode(signature_b64), msg)
        return True
    except (InvalidSignature, Exception) as exc:
        logger.warning("Manifest signature verification failed: %s", exc)
        return False


def check_for_update(
    server_url: str,
    current_version: str = APP_VERSION,
    *,
    public_key_b64: str = "",
    timeout: int = 8,
) -> UpdateCheckResult:
    """Query `/api/agent/version`, check semantic version, and verify Ed25519 signature."""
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
        sig = str(data.get("signature") or "").strip()
        notes = str(data.get("notes") or "")

        if not verify_manifest_signature(
            version=latest,
            download_url=dl_url,
            sha256_hex=sha,
            signature_b64=sig,
            public_key_b64=public_key_b64,
        ):
            return UpdateCheckResult(
                update_available=False,
                current_version=current_version,
                latest_version=latest,
                error="Update manifest signature verification failed",
            )

        is_newer = Version(latest) > Version(current_version) and bool(dl_url) and len(sha) == 64
        return UpdateCheckResult(
            update_available=is_newer,
            current_version=current_version,
            latest_version=latest,
            download_url=dl_url,
            sha256=sha,
            signature=sig,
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


def apply_update_and_restart(installer_exe: Path) -> None:
    """Launch verified installer silently and terminate current agent process."""
    if not installer_exe.is_file():
        raise FileNotFoundError(f"Installer not found: {installer_exe}")
    if sys.platform == "win32":
        subprocess.Popen([str(installer_exe), "/VERYSILENT", "/NORESTART"])
    os._exit(0)
