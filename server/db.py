"""Relational database engine, migrations, and seed data for Ankit Roy Print."""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher

from server.config import normalize_database_url

_HASHER = PasswordHasher()

_IDENTITY_TABLES = frozenset(
    {
        "shops",
        "users",
        "shop_invites",
        "rate_audit_logs",
        "subscription_payments",
        "orders",
        "order_files",
        "notification_logs",
    }
)

_BEGIN_STMTS = frozenset({"BEGIN", "BEGIN IMMEDIATE", "BEGIN EXCLUSIVE", "BEGIN TRANSACTION"})
_INSERT_TABLE_RE = re.compile(
    r'^\s*INSERT\s+(?:OR\s+IGNORE\s+)?INTO\s+(?:"?([a-zA-Z_][a-zA-Z0-9_]*)"?)\b',
    re.IGNORECASE,
)
_INSERT_OR_IGNORE_RE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", re.IGNORECASE)
_RETURNING_RE = re.compile(r"\bRETURNING\b", re.IGNORECASE)
_ON_CONFLICT_RE = re.compile(r"\bON\s+CONFLICT\b", re.IGNORECASE)


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def is_free_tier_shop(shop: Any) -> bool:
    return str(shop["expires_at"]).startswith("9999")


def slugify_shop_name(name: str, fallback: str = "") -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    if not cleaned:
        cleaned = re.sub(r"[^a-z0-9]+", "-", (fallback or "shop").strip().lower()).strip("-")
    return cleaned[:48] or "shop"


def generate_unique_shop_code(conn: Any) -> str:
    """Allocate a unique short `ARP-NNNN` shop code."""
    for _ in range(12):
        candidate = f"ARP-{secrets.randbelow(9000) + 1000}"
        row = conn.execute("SELECT id FROM shops WHERE shop_code = ?", (candidate,)).fetchone()
        if not row:
            return candidate
    return f"ARP-{secrets.token_hex(3).upper()}"


def generate_unique_shop_slug(conn: Any, shop_name: str, shop_code: str) -> str:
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


class HybridRow:
    """Row supporting both column-name lookup (`row['id']`, `dict(row)`) and positional access (`row[0]`)."""

    __slots__ = ("_columns", "_values", "_index")

    def __init__(self, columns: tuple[str, ...] | list[str], values: tuple[Any, ...] | list[Any]) -> None:
        self._columns = tuple(columns)
        self._values = tuple(values)
        self._index = {col: idx for idx, col in enumerate(self._columns)}

    def __getitem__(self, key: str | int | slice) -> Any:
        if isinstance(key, (int, slice)):
            return self._values[key]
        return self._values[self._index[key]]

    def get(self, key: str, default: Any = None) -> Any:
        idx = self._index.get(key)
        return self._values[idx] if idx is not None else default

    def keys(self) -> tuple[str, ...]:
        return self._columns

    def __contains__(self, key: object) -> bool:
        return key in self._index

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self) -> Iterator[Any]:
        return iter(self._values)

    def __repr__(self) -> str:
        pairs = ", ".join(f"{k}={v!r}" for k, v in zip(self._columns, self._values, strict=False))
        return f"HybridRow({pairs})"


def translate_sql_to_postgres(sql: str, *, escape_percent: bool = False) -> tuple[str, bool]:
    """Translate SQLite-style SQL (`?`, `INSERT OR IGNORE`, `BEGIN IMMEDIATE`) into PostgreSQL SQL."""
    stripped = sql.strip()
    while stripped.endswith(";"):
        stripped = stripped[:-1].rstrip()

    if re.sub(r"\s+", " ", stripped.upper()) in _BEGIN_STMTS:
        return "__NOOP_BEGIN__", False

    has_or_ignore = bool(_INSERT_OR_IGNORE_RE.match(stripped))
    if has_or_ignore:
        stripped = _INSERT_OR_IGNORE_RE.sub("INSERT INTO", stripped, count=1)

    out: list[str] = []
    i = 0
    n = len(stripped)
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = stripped[i]
        nxt = stripped[i + 1] if i + 1 < n else ""

        if in_line_comment:
            out.append("%%" if (escape_percent and ch == "%") else ch)
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                out.append("*/")
                in_block_comment = False
                i += 2
                continue
            out.append("%%" if (escape_percent and ch == "%") else ch)
            i += 1
            continue

        if in_single:
            out.append("%%" if (escape_percent and ch == "%") else ch)
            if ch == "'":
                if nxt == "'":
                    out.append("'")
                    i += 2
                    continue
                in_single = False
            i += 1
            continue

        if in_double:
            out.append("%%" if (escape_percent and ch == "%") else ch)
            if ch == '"':
                if nxt == '"':
                    out.append('"')
                    i += 2
                    continue
                in_double = False
            i += 1
            continue

        if ch == "-" and nxt == "-":
            out.append("--")
            in_line_comment = True
            i += 2
            continue

        if ch == "/" and nxt == "*":
            out.append("/*")
            in_block_comment = True
            i += 2
            continue

        if ch == "'":
            out.append("'")
            in_single = True
            i += 1
            continue

        if ch == '"':
            out.append('"')
            in_double = True
            i += 1
            continue

        if ch == "?":
            out.append("%s")
            i += 1
            continue

        if escape_percent and ch == "%":
            out.append("%%")
            i += 1
            continue

        out.append(ch)
        i += 1

    pg_sql = "".join(out)
    if has_or_ignore and not _ON_CONFLICT_RE.search(pg_sql):
        pg_sql = f"{pg_sql} ON CONFLICT DO NOTHING"

    expects_returning_id = False
    insert_match = _INSERT_TABLE_RE.match(pg_sql)
    if insert_match:
        table_name = insert_match.group(1).lower()
        if (
            table_name in _IDENTITY_TABLES
            and not _RETURNING_RE.search(pg_sql)
            and not _ON_CONFLICT_RE.search(pg_sql)
        ):
            pg_sql = f"{pg_sql} RETURNING id"
            expects_returning_id = True

    return pg_sql, expects_returning_id


class _PgCursorWrapper:
    """sqlite3.Cursor-compatible wrapper around psycopg execution results."""

    def __init__(
        self,
        *,
        rows: list[HybridRow] | None = None,
        rowcount: int = 0,
        lastrowid: int | None = None,
    ) -> None:
        self._rows = rows or []
        self._pos = 0
        self.rowcount = rowcount
        self.lastrowid = lastrowid

    def fetchone(self) -> HybridRow | None:
        if self._pos >= len(self._rows):
            return None
        row = self._rows[self._pos]
        self._pos += 1
        return row

    def fetchall(self) -> list[HybridRow]:
        if self._pos >= len(self._rows):
            return []
        remaining = self._rows[self._pos :]
        self._pos = len(self._rows)
        return remaining

    def __iter__(self) -> Iterator[HybridRow]:
        return iter(self.fetchall())

    def close(self) -> None:
        return None


class _PgConnectionWrapper:
    """sqlite3.Connection-compatible adapter over a psycopg connection."""

    is_postgres = True

    def __init__(self, raw_conn: Any) -> None:
        self._conn = raw_conn

    def execute(
        self,
        sql: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ) -> _PgCursorWrapper:
        bind_params: Any = None
        if params is not None:
            if isinstance(params, Mapping):
                bind_params = params
            else:
                seq = tuple(params)
                if seq:
                    bind_params = seq

        pg_sql, expects_returning_id = translate_sql_to_postgres(
            sql,
            escape_percent=bind_params is not None,
        )
        if pg_sql == "__NOOP_BEGIN__":
            self._conn.execute("SET LOCAL lock_timeout = '5s'")
            return _PgCursorWrapper(rows=[], rowcount=0, lastrowid=None)

        raw_cur = self._conn.execute(pg_sql, bind_params)
        rowcount = raw_cur.rowcount if raw_cur.rowcount is not None and raw_cur.rowcount >= 0 else 0
        if expects_returning_id:
            fetched = raw_cur.fetchone()
            last_id = int(fetched[0]) if fetched else None
            return _PgCursorWrapper(rows=[], rowcount=rowcount, lastrowid=last_id)

        if raw_cur.description is not None:
            columns = [desc.name for desc in raw_cur.description]
            raw_rows = raw_cur.fetchall()
            wrapped_rows = [HybridRow(columns, r) for r in raw_rows]
            return _PgCursorWrapper(rows=wrapped_rows, rowcount=rowcount, lastrowid=None)

        return _PgCursorWrapper(rows=[], rowcount=rowcount, lastrowid=None)

    def executescript(self, script: str) -> None:
        self._conn.execute(script)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


_SQLITE_SCHEMA_SQL = """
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
    email TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS platform_settings(
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS free_shop_codes(
    digest TEXT PRIMARY KEY,
    mobile TEXT NOT NULL,
    issued_by INTEGER REFERENCES users(id),
    expires_at TEXT NOT NULL,
    redeemed_at TEXT,
    redeemed_shop_id INTEGER REFERENCES shops(id),
    created_at TEXT,
    code_hint TEXT,
    grant_days INTEGER DEFAULT 0,
    code_ciphertext TEXT DEFAULT '',
    week_key TEXT DEFAULT '',
    is_auto_weekly INTEGER NOT NULL DEFAULT 0
);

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
CREATE INDEX IF NOT EXISTS idx_order_files_active_exp ON order_files(expires_at) WHERE deleted_at = '';
CREATE INDEX IF NOT EXISTS idx_rate_audit_shop ON rate_audit_logs(shop_id, changed_at);
"""


_PG_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS shops (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    shop_code TEXT NOT NULL UNIQUE,
    shop_slug TEXT NOT NULL DEFAULT '',
    shop_name TEXT NOT NULL,
    owner_name TEXT NOT NULL,
    mobile TEXT NOT NULL UNIQUE,
    city TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'OFF')),
    expires_at TEXT NOT NULL,
    rate_bw DOUBLE PRECISION NOT NULL DEFAULT 5.0,
    rate_color DOUBLE PRECISION NOT NULL DEFAULT 10.0,
    duplex_discount DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    a3_multiplier DOUBLE PRECISION NOT NULL DEFAULT 2.0,
    upi_id TEXT NOT NULL DEFAULT '',
    upi_display_name TEXT NOT NULL DEFAULT '',
    agent_token_hash TEXT NOT NULL,
    machine_id TEXT NOT NULL DEFAULT '',
    printer_name TEXT NOT NULL DEFAULT '',
    printer_status TEXT NOT NULL DEFAULT 'UNKNOWN',
    printer_message TEXT NOT NULL DEFAULT '',
    agent_last_seen TEXT NOT NULL DEFAULT '',
    allow_color INTEGER NOT NULL DEFAULT 1,
    allow_duplex INTEGER NOT NULL DEFAULT 1,
    allow_a3 INTEGER NOT NULL DEFAULT 1,
    allow_a5 INTEGER NOT NULL DEFAULT 0,
    allow_a6 INTEGER NOT NULL DEFAULT 0,
    allow_a7 INTEGER NOT NULL DEFAULT 0,
    allow_letter INTEGER NOT NULL DEFAULT 0,
    allow_legal INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    role TEXT NOT NULL CHECK (role IN ('ADMIN', 'SHOPKEEPER', 'STAFF')),
    shop_id INTEGER REFERENCES shops(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    mobile TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS platform_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS free_shop_codes (
    digest TEXT PRIMARY KEY,
    mobile TEXT NOT NULL,
    issued_by INTEGER REFERENCES users(id),
    expires_at TEXT NOT NULL,
    redeemed_at TEXT,
    redeemed_shop_id INTEGER REFERENCES shops(id),
    created_at TEXT,
    code_hint TEXT,
    grant_days INTEGER DEFAULT 0,
    code_ciphertext TEXT DEFAULT '',
    week_key TEXT DEFAULT '',
    is_auto_weekly INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS shop_invites (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used_at TEXT DEFAULT '',
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rate_audit_logs (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    changed_by INTEGER REFERENCES users(id),
    changed_by_name TEXT NOT NULL DEFAULT '',
    old_rate_bw DOUBLE PRECISION NOT NULL,
    old_rate_color DOUBLE PRECISION NOT NULL,
    new_rate_bw DOUBLE PRECISION NOT NULL,
    new_rate_color DOUBLE PRECISION NOT NULL,
    old_duplex_discount DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    new_duplex_discount DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    old_upi_id TEXT NOT NULL DEFAULT '',
    new_upi_id TEXT NOT NULL DEFAULT '',
    changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    days INTEGER NOT NULL,
    price DOUBLE PRECISION NOT NULL,
    popular INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS subscription_payments (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    plan_id TEXT NOT NULL REFERENCES plans(id),
    rzp_order_id TEXT NOT NULL UNIQUE,
    rzp_payment_id TEXT DEFAULT '',
    amount DOUBLE PRECISION NOT NULL,
    payment_method TEXT DEFAULT 'RAZORPAY',
    upi_utr TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'CREATED',
    verified_at TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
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
    rate_bw_snapshot DOUBLE PRECISION NOT NULL,
    rate_color_snapshot DOUBLE PRECISION NOT NULL,
    duplex_discount_snapshot DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    a3_multiplier_snapshot DOUBLE PRECISION NOT NULL DEFAULT 2.0,
    pricing_breakdown_json TEXT NOT NULL,
    calculated_amount DOUBLE PRECISION NOT NULL,
    hold_reason TEXT NOT NULL DEFAULT '',
    printer_assigned TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS order_files (
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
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
    id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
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
CREATE INDEX IF NOT EXISTS idx_order_files_active_exp ON order_files(expires_at) WHERE deleted_at = '';
CREATE INDEX IF NOT EXISTS idx_rate_audit_shop ON rate_audit_logs(shop_id, changed_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_shops_slug ON shops(shop_slug) WHERE shop_slug != '';
"""


class ServerDatabase:
    """Thread-safe dual-engine database store (Neon PostgreSQL pool or local WAL SQLite)."""

    def __init__(self, db_path: Path | None = None, *, database_url: str = "") -> None:
        self.db_path = Path(db_path) if db_path is not None else Path("./server_data/ankit_roy_print.db")
        self.database_url = normalize_database_url(database_url) if database_url else ""
        self.is_postgres = bool(self.database_url)
        self._pg_pool: Any = None
        if self.is_postgres:
            self._pg_pool = self._create_pg_pool(self.database_url)
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @staticmethod
    def _create_pg_pool(database_url: str) -> Any:
        try:
            from psycopg_pool import ConnectionPool
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL support requires psycopg[binary] and psycopg-pool (pip install -r requirements-server.txt)"
            ) from exc

        return ConnectionPool(
            conninfo=database_url,
            min_size=1,
            max_size=10,
            open=True,
            check=ConnectionPool.check_connection,
            max_idle=240.0,
            max_lifetime=1800.0,
            reconnect_timeout=30.0,
            timeout=20.0,
            kwargs={
                "connect_timeout": 15,
                "keepalives": 1,
                "keepalives_idle": 30,
                "keepalives_interval": 10,
                "keepalives_count": 5,
                "autocommit": False,
                "prepare_threshold": None,
            },
        )

    def close(self) -> None:
        """Close PostgreSQL connection pool cleanly on server shutdown."""
        if self._pg_pool is not None:
            self._pg_pool.close()
            self._pg_pool = None

    @contextmanager
    def connect(self) -> Iterator[Any]:
        if self.is_postgres:
            assert self._pg_pool is not None
            with self._pg_pool.connection() as raw_conn:
                yield _PgConnectionWrapper(raw_conn)
            return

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
        table_migrations = {
            "users": {
                "email": "TEXT NOT NULL DEFAULT ''",
            },
            "subscription_payments": {
                "payment_method": "TEXT DEFAULT 'RAZORPAY'",
                "upi_utr": "TEXT DEFAULT ''",
                "notes": "TEXT DEFAULT ''",
            },
            "free_shop_codes": {
                "code_hint": "TEXT",
                "grant_days": "INTEGER DEFAULT 0",
                "created_at": "TEXT",
                "redeemed_shop_id": "INTEGER REFERENCES shops(id)",
                "code_ciphertext": "TEXT DEFAULT ''",
                "week_key": "TEXT DEFAULT ''",
                "is_auto_weekly": "INTEGER NOT NULL DEFAULT 0",
            },
            "shops": {
                "allow_color": "INTEGER NOT NULL DEFAULT 1",
                "allow_duplex": "INTEGER NOT NULL DEFAULT 1",
                "allow_a3": "INTEGER NOT NULL DEFAULT 1",
                "allow_a5": "INTEGER NOT NULL DEFAULT 0",
                "allow_a6": "INTEGER NOT NULL DEFAULT 0",
                "allow_a7": "INTEGER NOT NULL DEFAULT 0",
                "allow_letter": "INTEGER NOT NULL DEFAULT 0",
                "allow_legal": "INTEGER NOT NULL DEFAULT 1",
                "shop_slug": "TEXT NOT NULL DEFAULT ''",
                "printer_name": "TEXT NOT NULL DEFAULT ''",
                "printer_status": "TEXT NOT NULL DEFAULT 'UNKNOWN'",
                "printer_message": "TEXT NOT NULL DEFAULT ''",
                "agent_last_seen": "TEXT NOT NULL DEFAULT ''",
            },
        }
        with self.connect() as conn:
            if self.is_postgres:
                conn.executescript(_PG_SCHEMA_SQL)
                for table, columns in table_migrations.items():
                    existing = {
                        r["column_name"]
                        for r in conn.execute(
                            """
                            SELECT column_name FROM information_schema.columns
                            WHERE table_schema = current_schema() AND table_name = ?
                            """,
                            (table,),
                        ).fetchall()
                    }
                    for name, definition in columns.items():
                        if name not in existing:
                            conn.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {name} {definition}")
            else:
                conn.executescript(_SQLITE_SCHEMA_SQL)
                for table, columns in table_migrations.items():
                    existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
                    for name, definition in columns.items():
                        if name not in existing:
                            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
                conn.execute(
                    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shops_slug ON shops(shop_slug) WHERE shop_slug != ''"
                )

            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email ON users(LOWER(email)) WHERE email != ''"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_free_codes_week ON free_shop_codes(week_key) WHERE week_key != ''"
            )

            missing_slugs = conn.execute(
                "SELECT id, shop_name, shop_code FROM shops WHERE shop_slug = ''"
            ).fetchall()
            for row in missing_slugs:
                slug = generate_unique_shop_slug(conn, row["shop_name"], row["shop_code"])
                conn.execute("UPDATE shops SET shop_slug = ? WHERE id = ?", (slug, row["id"]))

    def seed_defaults(
        self,
        *,
        admin_mobile: str,
        admin_password: str,
        admin_name: str,
        admin_email: str = "",
        bootstrap_shop: dict[str, Any] | None = None,
    ) -> None:
        now_dt = datetime.now(UTC)
        now = now_dt.isoformat(timespec="seconds")
        clean_email = (admin_email or "").strip().lower()
        plans = [
            ("membership50", "Monthly shop membership", 30, 50.0, 0),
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
                "SELECT id, email, mobile, password_hash FROM users WHERE role = 'ADMIN' ORDER BY id ASC LIMIT 1"
            ).fetchone()
            if not existing_admin:
                conn.execute(
                    """
                    INSERT INTO users (role, shop_id, name, mobile, email, password_hash, is_active, created_at)
                    VALUES ('ADMIN', NULL, ?, ?, ?, ?, 1, ?)
                    """,
                    (admin_name, admin_mobile, clean_email, _HASHER.hash(admin_password), now),
                )
            else:
                if clean_email and (existing_admin["email"] or "").lower() != clean_email:
                    conn.execute(
                        "UPDATE users SET email = ? WHERE id = ?",
                        (clean_email, existing_admin["id"]),
                    )
                if admin_password and (admin_password != "ChangeMeAdmin!123" or clean_email):
                    try:
                        same_pw = _HASHER.verify(existing_admin["password_hash"], admin_password)
                    except Exception:
                        same_pw = False
                    if not same_pw:
                        conn.execute(
                            "UPDATE users SET password_hash = ? WHERE id = ?",
                            (_HASHER.hash(admin_password), existing_admin["id"]),
                        )
                boot_mobile = str((bootstrap_shop or {}).get("mobile") or "").strip()
                if boot_mobile and existing_admin["mobile"] == boot_mobile and clean_email:
                    fallback_admin_mobile = f"admin:{clean_email}"
                    if not conn.execute("SELECT 1 FROM users WHERE mobile = ?", (fallback_admin_mobile,)).fetchone():
                        conn.execute(
                            "UPDATE users SET mobile = ? WHERE id = ?",
                            (fallback_admin_mobile, existing_admin["id"]),
                        )

            if bootstrap_shop and bootstrap_shop.get("name") and bootstrap_shop.get("mobile") and bootstrap_shop.get("password"):
                shop_name = str(bootstrap_shop["name"]).strip()
                owner_name = str(bootstrap_shop.get("owner") or shop_name).strip()
                shop_mobile = str(bootstrap_shop["mobile"]).strip()
                shop_pw = str(bootstrap_shop["password"])
                free_days = max(1, int(bootstrap_shop.get("free_days") or 30))
                has_shop = conn.execute("SELECT id FROM shops WHERE mobile = ?", (shop_mobile,)).fetchone()
                has_user = conn.execute("SELECT id FROM users WHERE mobile = ?", (shop_mobile,)).fetchone()
                if not has_shop and not has_user:
                    shop_code = generate_unique_shop_code(conn)
                    shop_slug = generate_unique_shop_slug(conn, shop_name, shop_code)
                    expires_at = (now_dt + timedelta(days=free_days)).isoformat(timespec="seconds")
                    agent_tok_hash = hashlib.sha256(secrets.token_urlsafe(32).encode("utf-8")).hexdigest()
                    shop_cur = conn.execute(
                        """
                        INSERT INTO shops (
                            shop_code, shop_slug, shop_name, owner_name, mobile, city, status,
                            expires_at, rate_bw, rate_color, duplex_discount, a3_multiplier,
                            upi_id, upi_display_name, agent_token_hash, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, '', 'ACTIVE', ?, 5.0, 10.0, 0.0, 2.0, '', ?, ?, ?, ?)
                        """,
                        (shop_code, shop_slug, shop_name, owner_name, shop_mobile, expires_at, shop_name, agent_tok_hash, now, now),
                    )
                    conn.execute(
                        """
                        INSERT INTO users (role, shop_id, name, mobile, email, password_hash, is_active, created_at)
                        VALUES ('SHOPKEEPER', ?, ?, ?, '', ?, 1, ?)
                        """,
                        (shop_cur.lastrowid, owner_name, shop_mobile, _HASHER.hash(shop_pw), now),
                    )
