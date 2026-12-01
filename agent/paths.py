"""Path resolution and runtime directories for Ankit Roy Print Agent."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from agent import DATA_DIR_NAME, LEGACY_DATA_DIR_NAME


@dataclass(frozen=True)
class AgentPaths:
    """Resolved file system locations for the desktop print agent."""

    data_dir: Path
    legacy_data_dir: Path
    config_file: Path
    db_path: Path
    temp_dir: Path
    daily_prints_dir: Path
    logs_dir: Path
    device_id_file: Path
    migration_marker: Path
    bundle_dir: Path
    app_dir: Path
    sumatra_path: Path
    logo_path: Path
    license_path: Path
    ui_dir: Path

    def ensure_dirs(self) -> None:
        """Create required runtime directories if absent."""
        for directory in (
            self.data_dir,
            self.temp_dir,
            self.daily_prints_dir,
            self.logs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


def _first_existing(candidates: list[Path]) -> Path:
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def resolve_paths(
    local_app_data: Path | None = None,
    bundle_dir: Path | None = None,
) -> AgentPaths:
    """Resolve data, asset, and executable paths for dev or frozen builds."""
    base_local = local_app_data or Path(os.environ.get("LOCALAPPDATA", r"C:\Users\Public"))
    data_dir = base_local / DATA_DIR_NAME
    legacy_data_dir = base_local / LEGACY_DATA_DIR_NAME

    if bundle_dir is not None:
        resolved_bundle = bundle_dir
        app_dir = bundle_dir
    elif getattr(sys, "frozen", False):
        resolved_bundle = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        app_dir = Path(sys.executable).parent
    else:
        resolved_bundle = Path(__file__).resolve().parent
        app_dir = resolved_bundle.parent

    sumatra_path = _first_existing(
        [
            resolved_bundle / "assets" / "SumatraPDF.exe",
            resolved_bundle / "SumatraPDF.exe",
            app_dir / "assets" / "SumatraPDF.exe",
            app_dir / "SumatraPDF.exe",
        ]
    )
    logo_path = _first_existing(
        [
            resolved_bundle / "assets" / "logo.ico",
            resolved_bundle / "logo.ico",
            app_dir / "assets" / "logo.ico",
            app_dir / "logo.ico",
        ]
    )
    license_path = _first_existing(
        [
            resolved_bundle / "assets" / "SUMATRAPDF_LICENSE.txt",
            resolved_bundle / "SUMATRAPDF_LICENSE.txt",
            app_dir / "assets" / "SUMATRAPDF_LICENSE.txt",
        ]
    )
    ui_dir = _first_existing(
        [
            resolved_bundle / "ui",
            resolved_bundle / "agent" / "ui",
            app_dir / "agent" / "ui",
        ]
    )

    return AgentPaths(
        data_dir=data_dir,
        legacy_data_dir=legacy_data_dir,
        config_file=data_dir / "config.json",
        db_path=data_dir / "local_history.db",
        temp_dir=data_dir / "temp_downloads",
        daily_prints_dir=data_dir / "daily_prints",
        logs_dir=data_dir / "logs",
        device_id_file=data_dir / ".device_id",
        migration_marker=data_dir / ".migrated_from_azad",
        bundle_dir=resolved_bundle,
        app_dir=app_dir,
        sumatra_path=sumatra_path,
        logo_path=logo_path,
        license_path=license_path,
        ui_dir=ui_dir,
    )
