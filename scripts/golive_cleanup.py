"""Local prelaunch cleanup. Default mode only lists reviewed IDs."""
import argparse
import hashlib
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "server_data/ankit_roy_print.db"
BACKUP = ROOT / "backups/20261201T111642Z/ankit_roy_print_20261201T111642Z.db"


def fingerprint(conn):
    digest = hashlib.sha256()
    for line in conn.iterdump():
        digest.update(line.encode())
        digest.update(b"\n")
    return digest.digest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-reviewed-order-1", action="store_true")
    apply = parser.parse_args().apply_reviewed_order_1
    mode = "rw" if apply else "ro"
    with sqlite3.connect(DB.as_uri() + "?mode=" + mode, uri=True) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        with sqlite3.connect(BACKUP.as_uri() + "?mode=ro", uri=True) as saved:
            if fingerprint(conn) != fingerprint(saved):
                raise SystemExit("Database changed since the reviewed backup. Stop and review again.")
        match = conn.execute("""
            SELECT o.id FROM orders o JOIN shops s ON s.id=o.shop_id
            WHERE o.id=1 AND o.order_code='ARP-DEMO01' AND s.id=1
              AND s.shop_slug='ankit-roy-demo-print-hub'
              AND NOT EXISTS (SELECT 1 FROM notification_logs WHERE order_id=o.id)
              AND NOT EXISTS (SELECT 1 FROM order_files WHERE order_id=o.id)
        """).fetchall()
        if match != [(1,)]:
            raise SystemExit("Candidate or dependencies changed.")
        print("orders: count=1 ids=[1]; other tables: count=0; physical files: count=0")
        if apply:
            conn.execute("DELETE FROM orders WHERE id=1 AND order_code='ARP-DEMO01'")
            if conn.total_changes != 1 or conn.execute("PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Unexpected changes. Rolling back.")
            print("Exact order removed on successful commit.")


if __name__ == "__main__":
    main()
