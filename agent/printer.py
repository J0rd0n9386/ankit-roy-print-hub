"""Printer enumeration, Win32 health checks, multi-printer routing, and SumatraPDF printing."""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent.security import _CREATE_NO_WINDOW, get_startupinfo

logger = logging.getLogger(__name__)

DEFAULT_PRINTER_LABEL = "Windows Default Printer"

_VALID_PAPER_SIZES = {
    "A4": "A4",
    "A3": "A3",
    "A5": "A5",
    "A6": "A6",
    "A7": "A7",
    "LETTER": "Letter",
    "LEGAL": "Legal",
}
_VALID_DUPLEX = {
    "simplex": "simplex",
    "none": "simplex",
    "duplex": "duplexlong",
    "duplexlong": "duplexlong",
    "long": "duplexlong",
    "duplexshort": "duplexshort",
    "short": "duplexshort",
}
_VALID_ORIENTATION = {"portrait", "landscape"}
_PAGE_RANGE_RE = re.compile(r"^[0-9,\-]+$")

_ERROR_STATE_REASONS = {
    3: "Printer low on paper",
    4: "Printer out of paper",
    5: "Printer low on toner/ink",
    6: "Printer out of toner/ink",
    7: "Printer door open",
    8: "Printer paper jam",
    9: "Printer offline",
    10: "Printer needs service",
    11: "Printer output bin full",
}
_BAD_PRINTER_STATUS = {
    1: "Printer error/other state",
    6: "Printer stopped",
    7: "Printer offline",
}


@dataclass(frozen=True)
class PrinterHealth:
    """Result of checking a Windows printer queue status."""

    name: str
    is_ready: bool
    printer_status: int = 3
    work_offline: bool = False
    error_state: int = 0
    reason: str = "Ready"


def _query_win32_printers() -> list[dict[str, Any]]:
    if sys.platform != "win32":
        return []
    ps_cmd = (
        "Get-CimInstance Win32_Printer | "
        "Select-Object Name, DriverName, Default, PrinterStatus, WorkOffline, DetectedErrorState | "
        "ConvertTo-Json -Compress"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_cmd],
        capture_output=True,
        text=True,
        timeout=8,
        check=True,
        startupinfo=get_startupinfo(),
        creationflags=_CREATE_NO_WINDOW,
    )
    raw = res.stdout.strip()
    if not raw:
        return []
    parsed = json.loads(raw)
    if isinstance(parsed, dict):
        return [parsed]
    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]
    return []


def get_installed_printers() -> list[str]:
    """Return installed printer names, always including Windows Default Printer first."""
    printers = [DEFAULT_PRINTER_LABEL]
    try:
        rows = _query_win32_printers()
        for row in rows:
            name = str(row.get("Name", "")).strip()
            if name and name not in printers:
                printers.append(name)
    except Exception as exc:
        logger.debug("Printer enumeration fallback: %s", exc)
    return printers


def is_virtual_printer(name: str, driver: str = "") -> bool:
    """Exclude known document/fax queues from unattended auto-selection."""
    value = f"{name} {driver}".casefold()
    return any(marker in value for marker in (
        "print to pdf", "microsoft xps", "onenote", "fax", "adobe pdf",
        "pdfcreator", "pdf24", "cute pdf", "cups-pdf",
    ))


def discover_printers() -> list[dict[str, object]]:
    """Return Windows queues with health and physical/virtual classification."""
    try:
        rows = _query_win32_printers()
    except Exception as exc:
        logger.warning("Printer discovery failed: %s", exc)
        return []
    result = []
    for row in rows:
        name = str(row.get("Name") or "").strip()
        if not name:
            continue
        health = check_printer_health(name, rows=rows)
        result.append({
            "name": name,
            "driver": str(row.get("DriverName") or ""),
            "isDefault": row.get("Default") is True,
            "isVirtual": is_virtual_printer(name, str(row.get("DriverName") or "")),
            "isReady": health.is_ready,
            "reason": health.reason,
        })
    return result


def auto_select_printer(details: list[dict[str, object]]) -> str | None:
    """Choose only when exactly one installed physical queue is healthy."""
    ready = [str(p["name"]) for p in details if p["isReady"] and not p["isVirtual"]]
    return ready[0] if len(ready) == 1 else None


def check_printer_health(target_printer: str, *, rows: list[dict[str, Any]] | None = None) -> PrinterHealth:
    """Check whether `target_printer` (or Windows default) is online and ready."""
    chosen = (target_printer or "").strip() or DEFAULT_PRINTER_LABEL
    if sys.platform != "win32":
        return PrinterHealth(name=chosen, is_ready=True, reason="Non-Windows simulated ready")

    try:
        rows = rows if rows is not None else _query_win32_printers()
    except Exception as exc:
        logger.warning("Win32 printer health query failed: %s", exc)
        return PrinterHealth(name=chosen, is_ready=False, reason="Printer status check unavailable")

    match: dict[str, Any] | None = None
    if chosen == DEFAULT_PRINTER_LABEL:
        match = next((r for r in rows if r.get("Default") is True), None)
    else:
        match = next((r for r in rows if str(r.get("Name", "")).strip() == chosen), None)

    if match is None:
        return PrinterHealth(
            name=chosen,
            is_ready=False,
            printer_status=7,
            work_offline=True,
            reason=f"Printer not found: {chosen}",
        )

    printer_status = int(match.get("PrinterStatus") or 3)
    work_offline = bool(match.get("WorkOffline"))
    error_state = int(match.get("DetectedErrorState") or 0)
    resolved_name = str(match.get("Name", chosen)).strip() or chosen

    if is_virtual_printer(resolved_name, str(match.get("DriverName") or "")):
        return PrinterHealth(
            name=resolved_name,
            is_ready=False,
            printer_status=printer_status,
            reason="Virtual PDF/Fax queue cannot print paper; select a physical printer",
        )

    if work_offline:
        return PrinterHealth(
            name=resolved_name,
            is_ready=False,
            printer_status=printer_status,
            work_offline=True,
            error_state=error_state,
            reason="Printer is set to Work Offline",
        )
    if error_state in _ERROR_STATE_REASONS:
        return PrinterHealth(
            name=resolved_name,
            is_ready=False,
            printer_status=printer_status,
            work_offline=work_offline,
            error_state=error_state,
            reason=_ERROR_STATE_REASONS[error_state],
        )
    if printer_status in _BAD_PRINTER_STATUS:
        return PrinterHealth(
            name=resolved_name,
            is_ready=False,
            printer_status=printer_status,
            work_offline=work_offline,
            error_state=error_state,
            reason=_BAD_PRINTER_STATUS[printer_status],
        )
    return PrinterHealth(
        name=resolved_name,
        is_ready=True,
        printer_status=printer_status,
        work_offline=False,
        error_state=error_state,
        reason="Ready",
    )


def select_printer_for_job(
    *,
    default_printer: str,
    printer_bw: str = "",
    printer_color: str = "",
    printer_a3: str = "",
    color_mode: str = "bw",
    paper_size: str = "A4",
) -> str:
    """Route job to specialized printer when configured, else default printer."""
    paper_norm = (paper_size or "A4").strip().upper()
    color_norm = (color_mode or "bw").strip().lower()
    if paper_norm == "A3" and printer_a3.strip():
        return printer_a3.strip()
    if color_norm in {"color", "colour"} and printer_color.strip():
        return printer_color.strip()
    if color_norm in {"bw", "monochrome", "grayscale"} and printer_bw.strip():
        return printer_bw.strip()
    return (default_printer or "").strip() or DEFAULT_PRINTER_LABEL


def build_sumatra_print_settings(
    *,
    copies: int = 1,
    color_mode: str = "bw",
    custom_pages: str | None = None,
    duplex_mode: str = "simplex",
    paper_size: str = "A4",
    orientation: str = "portrait",
) -> str:
    """Build sanitized SumatraPDF `-print-settings` argument string."""
    settings: list[str] = []

    if custom_pages is not None:
        cleaned = str(custom_pages).replace(" ", "").strip()
        if cleaned and cleaned.lower() != "none":
            if not _PAGE_RANGE_RE.match(cleaned):
                raise ValueError(f"Invalid custom page range: {custom_pages}")
            settings.append(cleaned)

    color_flag = "color" if str(color_mode).lower() in {"color", "colour"} else "monochrome"
    settings.append(color_flag)

    duplex_key = str(duplex_mode or "simplex").strip().lower()
    if duplex_key in _VALID_DUPLEX:
        settings.append(_VALID_DUPLEX[duplex_key])

    paper_key = str(paper_size or "A4").strip().upper()
    if paper_key in _VALID_PAPER_SIZES:
        settings.append(f"paper={_VALID_PAPER_SIZES[paper_key]}")

    orient_key = str(orientation or "portrait").strip().lower()
    if orient_key in _VALID_ORIENTATION:
        settings.append(orient_key)

    safe_copies = max(1, min(999, int(copies or 1)))
    settings.append(f"{safe_copies}x")
    return ",".join(settings)


def build_sumatra_command(
    sumatra_path: Path,
    file_path: Path,
    *,
    copies: int = 1,
    color_mode: str = "bw",
    custom_pages: str | None = None,
    target_printer: str = DEFAULT_PRINTER_LABEL,
    duplex_mode: str = "simplex",
    paper_size: str = "A4",
    orientation: str = "portrait",
) -> list[str]:
    """Construct complete silent SumatraPDF CLI command."""
    settings_str = build_sumatra_print_settings(
        copies=copies,
        color_mode=color_mode,
        custom_pages=custom_pages,
        duplex_mode=duplex_mode,
        paper_size=paper_size,
        orientation=orientation,
    )
    cmd = [str(sumatra_path)]
    printer_clean = (target_printer or "").strip()
    if printer_clean and printer_clean != DEFAULT_PRINTER_LABEL:
        cmd.extend(["-print-to", printer_clean])
    else:
        cmd.append("-print-to-default")
    cmd.extend(["-silent", "-print-settings", settings_str, str(file_path)])
    return cmd


def print_pdf(
    sumatra_path: Path,
    file_path: Path,
    *,
    copies: int = 1,
    color_mode: str = "bw",
    custom_pages: str | None = None,
    target_printer: str = DEFAULT_PRINTER_LABEL,
    duplex_mode: str = "simplex",
    paper_size: str = "A4",
    orientation: str = "portrait",
    timeout_seconds: int = 120,
) -> tuple[bool, str]:
    """Invoke SumatraPDF silently to print a local PDF file."""
    if not sumatra_path.is_file():
        return False, f"SumatraPDF.exe not found at {sumatra_path}"
    if not file_path.is_file():
        return False, f"Document not found: {file_path}"

    try:
        cmd = build_sumatra_command(
            sumatra_path,
            file_path,
            copies=copies,
            color_mode=color_mode,
            custom_pages=custom_pages,
            target_printer=target_printer,
            duplex_mode=duplex_mode,
            paper_size=paper_size,
            orientation=orientation,
        )
        subprocess.run(
            cmd,
            check=True,
            timeout=timeout_seconds,
            capture_output=True,
            startupinfo=get_startupinfo(),
            creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        return True, "Success"
    except Exception as exc:
        return False, str(exc)
