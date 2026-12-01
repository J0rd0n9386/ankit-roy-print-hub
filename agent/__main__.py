"""Entrypoint for Ankit Roy Print Windows Desktop Agent."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from agent.config import ConfigStore
from agent.local_db import LocalDatabase, cleanup_old_files
from agent.migrate import create_desktop_shortcut, migrate_legacy_data
from agent.paths import resolve_paths
from agent.security import get_machine_fingerprint
from agent.sync_client import AgentSyncWorker
from agent.ui_host import AppBridge, launch_agent_window


def _configure_logging(logs_dir) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "agent.log"
    handler = RotatingFileHandler(log_file, maxBytes=2 * 1024 * 1024, backupCount=4, encoding="utf-8")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[handler],
    )


def main() -> None:
    paths = resolve_paths()
    paths.ensure_dirs()
    _configure_logging(paths.logs_dir)
    migrate_legacy_data(paths)
    cleanup_old_files([paths.daily_prints_dir, paths.temp_dir])
    create_desktop_shortcut(paths)

    config = ConfigStore(paths.config_file)
    db = LocalDatabase(paths.db_path)
    machine_id = get_machine_fingerprint(paths.device_id_file)
    worker = AgentSyncWorker(paths=paths, config=config, db=db, machine_id=machine_id)
    bridge = AppBridge(paths=paths, config=config, db=db, worker=worker, machine_id=machine_id)

    worker.start()
    launch_agent_window(paths=paths, config=config, db=db, worker=worker, bridge=bridge)


if __name__ == "__main__":
    main()
