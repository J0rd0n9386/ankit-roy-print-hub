"""Windows DPAPI secret encryption, machine fingerprinting, and path confinement."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import hashlib
import logging
import subprocess
import sys
import uuid
from pathlib import Path

logger = logging.getLogger(__name__)

_DPAPI_PREFIX = "dpapi:"
_PLAIN_DEV_PREFIX = "plain:"
_CREATE_NO_WINDOW = 0x08000000


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _make_blob(raw: bytes) -> tuple[_DATA_BLOB, ctypes.Array[ctypes.c_ubyte]]:
    buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    return _DATA_BLOB(len(raw), buf), buf


def _dpapi_protect(raw: bytes) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_in, _buf = _make_blob(raw)
    blob_out = _DATA_BLOB()
    if not crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        "AnkitRoyPrintSecret",
        None,
        None,
        None,
        0,
        ctypes.byref(blob_out),
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _dpapi_unprotect(encrypted: bytes) -> bytes:
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_in, _buf = _make_blob(encrypted)
    blob_out = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(
        ctypes.byref(blob_in),
        None,
        None,
        None,
        None,
        0,
        ctypes.byref(blob_out),
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def protect_secret(plaintext: str) -> str:
    """Encrypt a sensitive string using Windows DPAPI (or marked fallback on non-Windows)."""
    if not plaintext:
        return ""
    raw = plaintext.encode("utf-8")
    if sys.platform == "win32":
        encrypted = _dpapi_protect(raw)
        return _DPAPI_PREFIX + base64.b64encode(encrypted).decode("ascii")
    return _PLAIN_DEV_PREFIX + base64.b64encode(raw).decode("ascii")


def unprotect_secret(stored: str) -> str:
    """Decrypt a DPAPI-protected string. Empty string on empty/corrupt input."""
    if not stored:
        return ""
    if stored.startswith(_DPAPI_PREFIX):
        if sys.platform != "win32":
            return ""
        try:
            payload = base64.b64decode(stored[len(_DPAPI_PREFIX) :])
            return _dpapi_unprotect(payload).decode("utf-8")
        except Exception as exc:
            logger.warning("Failed to decrypt DPAPI secret: %s", exc)
            return ""
    if stored.startswith(_PLAIN_DEV_PREFIX):
        try:
            return base64.b64decode(stored[len(_PLAIN_DEV_PREFIX) :]).decode("utf-8")
        except Exception:
            return ""
    return stored


def get_startupinfo() -> subprocess.STARTUPINFO | None:
    """Hide child console windows on Windows."""
    if sys.platform != "win32":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = subprocess.SW_HIDE
    return si


def _read_windows_machine_guid() -> str:
    if sys.platform != "win32":
        return ""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "MachineGuid")
            if isinstance(val, str) and len(val.strip()) >= 8:
                return val.strip()
    except Exception:
        pass
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_ComputerSystemProduct).UUID"],
            capture_output=True,
            text=True,
            timeout=4,
            check=True,
            startupinfo=get_startupinfo(),
            creationflags=_CREATE_NO_WINDOW,
        )
        val = res.stdout.strip()
        if val and val.upper() not in {"FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF"}:
            return val
    except Exception:
        pass
    return ""


def get_machine_fingerprint(device_id_file: Path) -> str:
    """Return a stable, non-colliding machine fingerprint (`PC-<16HEX>`).

    Combines OS MachineGuid/SMBIOS UUID with a persistent per-install UUID
    stored DPAPI-protected inside `device_id_file`, avoiding the legacy
    `PC-MAIN-NODE` shared collision.
    """
    install_id = ""
    if device_id_file.exists():
        install_id = unprotect_secret(device_id_file.read_text(encoding="utf-8").strip())
    if not install_id:
        install_id = uuid.uuid4().hex
        device_id_file.parent.mkdir(parents=True, exist_ok=True)
        device_id_file.write_text(protect_secret(install_id), encoding="utf-8")

    hw_guid = _read_windows_machine_guid()
    digest = hashlib.sha256(f"{hw_guid}:{install_id}".encode()).hexdigest()[:16].upper()
    return f"PC-{digest}"


def ensure_path_within(base_dir: Path, candidate: Path) -> Path:
    """Resolve `candidate` and guarantee it stays within `base_dir`."""
    resolved_base = base_dir.resolve()
    resolved_target = candidate.resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise ValueError(f"Path escapes allowed directory: {candidate}") from exc
    return resolved_target
