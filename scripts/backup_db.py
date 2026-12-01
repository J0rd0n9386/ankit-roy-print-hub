"""Online SQLite backup utility using sqlite3.Connection.backup()."""

from __future__ import annotations

import argparse
import sqlite3
from datetime import UTC, datetime
from pathlib import Path


def backup_sqlite(source_db: Path, backup_dir: Path) -> Path:
    if not source_db.is_file():
        raise FileNotFoundError(f"Database not found: {source_db}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = backup_dir / f"{source_db.stem}_{stamp}.db"
    src = sqlite3.connect(str(source_db))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
        integrity = dst.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {integrity}")
    finally:
        dst.close()
        src.close()
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Back up Ankit Roy Print SQLite DB")
    parser.add_argument("--db", type=Path, default=Path("./server_data/ankit_roy_print.db"))
    parser.add_argument("--out", type=Path, default=Path("./backups"))
    args = parser.parse_args()
    created = backup_sqlite(args.db, args.out)
    print(f"Verified backup created at: {created}")
