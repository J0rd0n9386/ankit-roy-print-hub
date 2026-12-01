"""Automatic AzadPrintAgent -> AnkitRoyPrintAgent migration and safe shortcut management."""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from agent import LEGACY_SHORTCUT_NAME, SHORTCUT_NAME
from agent.paths import AgentPaths
from agent.security import _CREATE_NO_WINDOW, get_startupinfo, protect_secret

logger = logging.getLogger(__name__)


def _is_valid_sqlite(db_file: Path) -> bool:
    if not db_file.is_file() or db_file.stat().st_size == 0:
        return False
    try:
        conn = sqlite3.connect(str(db_file))
        try:
            conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        finally:
            conn.close()
        return True
    except Exception:
        return False


def migrate_legacy_data(paths: AgentPaths) -> dict[str, object]:
    """Migrate history, files, and sanitized config from `AzadPrintAgent` once.

    Legacy `RAZORPAY_KEY_SECRET` is intentionally dropped, and `AGENT_TOKEN`
    is re-encrypted using Windows DPAPI.
    """
    paths.ensure_dirs()
    result: dict[str, object] = {
        "migrated": False,
        "dbCopied": False,
        "configMigrated": False,
        "filesCopied": 0,
    }
    if paths.migration_marker.exists() or not paths.legacy_data_dir.is_dir():
        return result

    legacy_db = paths.legacy_data_dir / "local_history.db"
    if not paths.db_path.exists() and _is_valid_sqlite(legacy_db):
        shutil.copy2(legacy_db, paths.db_path)
        result["dbCopied"] = True

    legacy_daily = paths.legacy_data_dir / "daily_prints"
    copied_files = 0
    if legacy_daily.is_dir():
        for entry in legacy_daily.iterdir():
            if entry.is_file():
                target = paths.daily_prints_dir / entry.name
                if not target.exists():
                    shutil.copy2(entry, target)
                    copied_files += 1
    result["filesCopied"] = copied_files

    legacy_cfg_path = paths.legacy_data_dir / "config.json"
    if not paths.config_file.exists() and legacy_cfg_path.is_file():
        try:
            raw_cfg = json.loads(legacy_cfg_path.read_text(encoding="utf-8"))
            if isinstance(raw_cfg, dict):
                raw_token = str(raw_cfg.get("AGENT_TOKEN", "")).strip()
                migrated_cfg = {
                    "SHOP_ID": str(raw_cfg.get("SHOP_ID", "")).strip().upper(),
                    "AGENT_TOKEN_ENC": protect_secret(raw_token) if raw_token else "",
                    "SHOP_NAME": str(raw_cfg.get("SHOP_NAME", "")).strip(),
                    "PHONE": str(raw_cfg.get("PHONE", "")).strip(),
                    "RATE_BW": round(float(raw_cfg.get("RATE_BW", 5) or 5), 2),
                    "RATE_COLOR": round(float(raw_cfg.get("RATE_COLOR", 10) or 10), 2),
                    "SELECTED_PRINTER": str(raw_cfg.get("SELECTED_PRINTER", "")).strip(),
                    "SOUND_ENABLED": bool(raw_cfg.get("SOUND_ENABLED", True)),
                    "THEME": "light" if raw_cfg.get("THEME") == "light" else "dark",
                }
                paths.config_file.write_text(
                    json.dumps(migrated_cfg, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                result["configMigrated"] = True
        except Exception as exc:
            logger.warning("Legacy config migration failed cleanly: %s", exc)

    paths.migration_marker.write_text("migrated\n", encoding="utf-8")
    result["migrated"] = True
    return result


def create_desktop_shortcut(
    paths: AgentPaths,
    desktop_dir: Path | None = None,
) -> bool:
    """Create `Ankit Roy Print Agent.lnk` safely via env vars and remove legacy shortcut."""
    if sys.platform != "win32":
        return False

    desktop = desktop_dir or (Path.home() / "Desktop")
    if not desktop.exists():
        return False

    legacy_lnk = desktop / LEGACY_SHORTCUT_NAME
    if legacy_lnk.exists():
        try:
            legacy_lnk.unlink()
        except OSError:
            pass

    shortcut_path = desktop / SHORTCUT_NAME
    if getattr(sys, "frozen", False):
        target_path = sys.executable
        args = ""
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        target_path = str(pythonw if pythonw.exists() else Path(sys.executable))
        args = f'"{paths.app_dir / "run_agent.py"}"'

    icon_target = str(paths.logo_path if paths.logo_path.exists() else target_path)
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        "$s = $ws.CreateShortcut($env:ARP_SHORTCUT_PATH); "
        "$s.TargetPath = $env:ARP_TARGET_PATH; "
        "$s.Arguments = $env:ARP_ARGS; "
        "$s.WorkingDirectory = $env:ARP_WORK_DIR; "
        "$s.IconLocation = ($env:ARP_ICON_PATH + ',0'); "
        "$s.Description = 'Ankit Roy Print Desktop Client Agent'; "
        "$s.Save()"
    )
    env = os.environ.copy()
    env.update(
        {
            "ARP_SHORTCUT_PATH": str(shortcut_path),
            "ARP_TARGET_PATH": target_path,
            "ARP_ARGS": args,
            "ARP_WORK_DIR": str(paths.app_dir),
            "ARP_ICON_PATH": icon_target,
        }
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            check=True,
            timeout=10,
            env=env,
            startupinfo=get_startupinfo(),
            creationflags=_CREATE_NO_WINDOW,
        )
        return True
    except Exception as exc:
        logger.warning("Shortcut creation skipped: %s", exc)
        return False
