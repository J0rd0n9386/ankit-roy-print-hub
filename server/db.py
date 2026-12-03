"""Relational database engine, migrations, and seed data for Ankit Roy Print."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from argon2 import PasswordHasher

_HASHER = PasswordHasher()


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def is_free_tier_shop(shop) -> bool:
    return str(shop["expires_at"]).startswith("9999")


def slugify_shop_name(name: str, fallback: str = "") -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    if not cleaned:
        cleaned = re.sub(r"[^a-z0-9]+", "-", (fallback or "shop").strip().lower()).strip("-")
    return cleaned[:48] or "shop"


def generate_unique_shop_slug(conn: sqlite3.Connection, shop_name: str, shop_code: str) -> str:
    base = slugify_shop_name(shop_name, fallback=shop_code)
    candidate = base
    suffix = 2
    while conn.execute(
        "SELECT id FROM shops WHERE LOWER(shop_slug) = LOWER(?)",
        (candidate,),
    ).fetchone():
        candidate = f"{base[:42]}-{suffix}"
        suffix += 1
    return candidate


class ServerDatabase:
    """Thread-safe WAL SQLite store with explicit foreign-key enforcement."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=5000")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS shops (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    shop_code TEXT NOT NULL UNIQUE,
                    shop_slug TEXT NOT NULL DEFAULT '',
                    shop_name TEXT NOT NULL,
                    owner_name TEXT NOT NULL,
                    mobile TEXT NOT NULL UNIQUE,
                    city TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'OFF')),
                    expires_at TEXT NOT NULL,
                    rate_bw REAL NOT NULL DEFAULT 5.0,
                    rate_color REAL NOT NULL DEFAULT 10.0,
                    duplex_discount REAL NOT NULL DEFAULT 0.0,
                    a3_multiplier REAL NOT NULL DEFAULT 2.0,
                    upi_id TEXT NOT NULL DEFAULT '',
                    upi_display_name TEXT NOT NULL DEFAULT '',
                    agent_token_hash TEXT NOT NULL,
                    machine_id TEXT NOT NULL DEFAULT '',
                    printer_name TEXT NOT NULL DEFAULT '',
                    printer_status TEXT NOT NULL DEFAULT 'UNKNOWN',
                    printer_message TEXT NOT NULL DEFAULT '',
                    agent_last_seen TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL CHECK (role IN ('ADMIN', 'SHOPKEEPER', 'STAFF')),
                    shop_id INTEGER REFERENCES shops(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    mobile TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS platform_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS free_shop_codes(digest TEXT PRIMARY KEY,mobile TEXT NOT NULL,issued_by INTEGER REFERENCES users(id),expires_at TEXT NOT NULL,redeemed_at TEXT,redeemed_shop_id INTEGER REFERENCES shops(id),created_at TEXT,code_hint TEXT,grant_days INTEGER DEFAULT 0);
                CREATE TABLE IF NOT EXISTS shop_invites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
                    token_hash TEXT NOT NULL UNIQUE,
                    expires_at TEXT NOT NULL,
                    used_at TEXT DEFAULT '',
                    created_by INTEGER REFERENCES users(id),
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rate_audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
                    changed_by INTEGER REFERENCES users(id),
                    changed_by_name TEXT NOT NULL DEFAULT '',
                    old_rate_bw REAL NOT NULL,
                    old_rate_color REAL NOT NULL,
                    new_rate_bw REAL NOT NULL,
                    new_rate_color REAL NOT NULL,
                    old_duplex_discount REAL NOT NULL DEFAULT 0.0,
                    new_duplex_discount REAL NOT NULL DEFAULT 0.0,
                    old_upi_id TEXT NOT NULL DEFAULT '',
                    new_upi_id TEXT NOT NULL DEFAULT '',
                    changed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS plans (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    days INTEGER NOT NULL,
                    price REAL NOT NULL,
                    popular INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS subscription_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
                    plan_id TEXT NOT NULL REFERENCES plans(id),
                    rzp_order_id TEXT NOT NULL UNIQUE,
                    rzp_payment_id TEXT DEFAULT '',
                    amount REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'CREATED',
                    verified_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
                    order_code TEXT NOT NULL UNIQUE,
                    customer_name TEXT NOT NULL DEFAULT '',
                    customer_phone TEXT NOT NULL DEFAULT '',
                    payment_method TEXT NOT NULL CHECK (payment_method IN ('UPI', 'RAZORPAY', 'COUNTER')),
                    payment_status TEXT NOT NULL DEFAULT 'PENDING' CHECK (payment_status IN ('PENDING', 'VERIFIED', 'PAID', 'FAILED')),
                    upi_utr TEXT NOT NULL DEFAULT '',
                    rzp_order_id TEXT NOT NULL DEFAULT '',
                    rzp_payment_id TEXT NOT NULL DEFAULT '',
                    print_status TEXT NOT NULL DEFAULT 'PAYMENT_PENDING' CHECK (print_status IN ('PAYMENT_PENDING', 'QUEUED', 'PRINTING', 'ON_HOLD', 'COMPLETED', 'FAILED', 'CANCELLED')),
                    copies INTEGER NOT NULL DEFAULT 1,
                    color_mode TEXT NOT NULL DEFAULT 'bw',
                    duplex_mode TEXT NOT NULL DEFAULT 'simplex',
                    paper_size TEXT NOT NULL DEFAULT 'A4',
                    orientation TEXT NOT NULL DEFAULT 'portrait',
                    custom_pages TEXT DEFAULT '',
                    total_pages INTEGER NOT NULL DEFAULT 1,
                    billed_pages INTEGER NOT NULL DEFAULT 1,
                    rate_bw_snapshot REAL NOT NULL,
                    rate_color_snapshot REAL NOT NULL,
                    duplex_discount_snapshot REAL NOT NULL DEFAULT 0.0,
                    a3_multiplier_snapshot REAL NOT NULL DEFAULT 2.0,
                    pricing_breakdown_json TEXT NOT NULL,
                    calculated_amount REAL NOT NULL,
                    hold_reason TEXT NOT NULL DEFAULT '',
                    printer_assigned TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS order_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
                    storage_key TEXT NOT NULL UNIQUE,
                    original_filename TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    page_count INTEGER NOT NULL DEFAULT 1,
                    expires_at TEXT NOT NULL,
                    deleted_at TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS notification_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    shop_id INTEGER REFERENCES shops(id) ON DELETE CASCADE,
                    order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE,
                    channel TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_orders_shop_status ON orders(shop_id, print_status, created_at);
                CREATE INDEX IF NOT EXISTS idx_order_files_order ON order_files(order_id);
                CREATE INDEX IF NOT EXISTS idx_rate_audit_shop ON rate_audit_logs(shop_id, changed_at);
                """
            )
            for table, columns in {
                "subscription_payments": {"payment_method":"TEXT DEFAULT 'RAZORPAY'", "upi_utr":"TEXT DEFAULT ''","notes":"TEXT DEFAULT ''"},
                "free_shop_codes": {"code_hint":"TEXT","grant_days":"INTEGER DEFAULT 0","created_at":"TEXT","redeemed_shop_id":"INTEGER REFERENCES shops(id)"}
            }.items():
                existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
                for name, definition in columns.items():
                    if name not in existing:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            existing_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(shops)").fetchall()
            }
            for col_name, col_def in (
                ("allow_color", "INTEGER NOT NULL DEFAULT 1"),
                ("allow_duplex", "INTEGER NOT NULL DEFAULT 1"),
                ("allow_a3", "INTEGER NOT NULL DEFAULT 1"),
                ("allow_a5", "INTEGER NOT NULL DEFAULT 0"),
                ("allow_a6", "INTEGER NOT NULL DEFAULT 0"),
                ("allow_a7", "INTEGER NOT NULL DEFAULT 0"),
                ("allow_letter", "INTEGER NOT NULL DEFAULT 0"),
                ("allow_legal", "INTEGER NOT NULL DEFAULT 1"),
                ("shop_slug", "TEXT NOT NULL DEFAULT ''"),
                ("printer_name", "TEXT NOT NULL DEFAULT ''"),
                ("printer_status", "TEXT NOT NULL DEFAULT 'UNKNOWN'"),
                ("printer_message", "TEXT NOT NULL DEFAULT ''"),
                ("agent_last_seen", "TEXT NOT NULL DEFAULT ''"),
            ):
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE shops ADD COLUMN {col_name} {col_def}")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_shops_slug ON shops(shop_slug) WHERE shop_slug != ''"
            )
            missing_slugs = conn.execute(
                "SELECT id, shop_name, shop_code FROM shops WHERE shop_slug = ''"
            ).fetchall()
            for row in missing_slugs:
                slug = generate_unique_shop_slug(conn, row["shop_name"], row["shop_code"])
                conn.execute("UPDATE shops SET shop_slug = ? WHERE id = ?", (slug, row["id"]))

    def seed_defaults(self, *, admin_mobile: str, admin_password: str, admin_name: str) -> None:
        now = utc_now_iso()
        plans = [
            ("membership50","Monthly shop membership",30,50.0,0),
            ("1m", "1 Month / 1 महीना", 30, 199.0, 0),
            ("3m", "3 Months / 3 महीने", 90, 499.0, 1),
            ("6m", "6 Months / 6 महीने", 180, 899.0, 0),
            ("1y", "1 Year / 1 साल", 365, 1499.0, 0),
        ]
        with self.connect() as conn:
            for pid, pname, days, price, pop in plans:
                conn.execute(
                    """
                    INSERT INTO plans (id, name, days, price, popular, is_active)
                    VALUES (?, ?, ?, ?, ?, 1)
                    ON CONFLICT(id) DO UPDATE SET name=excluded.name, days=excluded.days, price=excluded.price, popular=excluded.popular
                    """,
                    (pid, pname, days, price, pop),
                )
            existing_admin = conn.execute(
                "SELECT id FROM users WHERE role = 'ADMIN' LIMIT 1"
            ).fetchone()
            if not existing_admin:
                conn.execute(
                    """
                    INSERT INTO users (role, shop_id, name, mobile, password_hash, is_active, created_at)
                    VALUES ('ADMIN', NULL, ?, ?, ?, 1, ?)
                    """,
                    (admin_name, admin_mobile, _HASHER.hash(admin_password), now),
                )
