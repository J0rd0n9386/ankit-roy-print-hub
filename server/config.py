"""Environment-driven settings for the Ankit Roy Print backend server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from dotenv import load_dotenv


def normalize_database_url(raw_url: str) -> str:
    """Normalize Postgres DATABASE_URL (`postgres://` -> `postgresql://`) and default sslmode=require."""
    clean = (raw_url or "").strip()
    if not clean:
        return ""
    lowered = clean.lower()
    if lowered.startswith("postgres://"):
        clean = "postgresql://" + clean[len("postgres://") :]
    elif not lowered.startswith("postgresql://"):
        raise RuntimeError("DATABASE_URL must start with postgres:// or postgresql://")

    parts = urlsplit(clean)
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    if not any(k.lower() == "sslmode" for k, _ in query_pairs):
        query_pairs.append(("sslmode", "require"))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query_pairs), parts.fragment))


@dataclass(frozen=True)
class ServerSettings:
    """Server configuration loaded from environment variables."""

    app_name: str
    app_env: str
    base_url: str
    database_path: Path
    upload_dir: Path
    secret_key: str
    admin_mobile: str
    admin_password: str
    admin_name: str
    razorpay_key_id: str
    razorpay_key_secret: str
    razorpay_webhook_secret: str
    notification_webhook_url: str
    file_ttl_minutes: int
    agent_release_version: str
    agent_download_url: str
    agent_sha256: str
    agent_update_signature: str = ""
    platform_upi_id: str = ""
    platform_upi_name: str = "Ankit Roy Print Hub"
    database_url: str = ""
    cors_origins: tuple[str, ...] = ()
    admin_email: str = ""
    bootstrap_shop_name: str = ""
    bootstrap_shop_owner: str = ""
    bootstrap_shop_mobile: str = ""
    bootstrap_shop_password: str = ""
    bootstrap_shop_free_days: int = 30


def load_settings() -> ServerSettings:
    """Load runtime server settings from environment variables."""
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        load_dotenv(override=False)

    app_env = os.environ.get("APP_ENV", "development").strip().lower()
    secret_key = os.environ.get("SECRET_KEY", "dev-only-insecure-secret-change-me-32bytes")
    if app_env == "production" and (
        len(secret_key) < 32 or "change-me" in secret_key or "dev-only" in secret_key
    ):
        raise RuntimeError("SECRET_KEY must be a strong 32+ char secret in production")

    raw_base_url = (
        os.environ.get("BASE_URL", "").strip()
        or os.environ.get("RENDER_EXTERNAL_URL", "").strip()
    )
    base_url = (raw_base_url or "http://127.0.0.1:8000").rstrip("/")
    admin_mobile = os.environ.get("ADMIN_MOBILE", "").strip()
    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    if app_env == "production":
        origin = urlsplit(base_url)
        if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
                or origin.path or origin.query or origin.fragment or origin.hostname in {"localhost", "127.0.0.1", "::1"}):
            raise RuntimeError("BASE_URL must specify the production HTTPS origin")
        if not admin_mobile and not admin_email:
            raise RuntimeError("ADMIN_MOBILE or ADMIN_EMAIL is required in production")
        if not os.environ.get("ADMIN_PASSWORD", "").strip():
            raise RuntimeError("ADMIN_PASSWORD is required in production")
        if os.environ["ADMIN_PASSWORD"] == "ChangeMeAdmin!123":
            raise RuntimeError("Replace the example ADMIN_PASSWORD in production")
        razorpay_values = (
            os.environ.get("RAZORPAY_KEY_ID", "").strip(),
            os.environ.get("RAZORPAY_KEY_SECRET", "").strip(),
            os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip(),
        )
        if any(razorpay_values) and (
            not all(razorpay_values) or not razorpay_values[0].startswith("rzp_live_")
        ):
            raise RuntimeError("Production Razorpay requires a complete live key and webhook set")

    if not admin_mobile:
        admin_mobile = f"admin:{admin_email}" if admin_email else "9999999999"

    default_upload_dir = "/tmp/print_uploads" if app_env == "production" else "./server_data/uploads"
    upload_dir_raw = os.environ.get("UPLOAD_DIR", "").strip() or default_upload_dir
    raw_database_url = os.environ.get("DATABASE_URL", "").strip()
    database_url = normalize_database_url(raw_database_url) if raw_database_url else ""
    cors_origins = tuple(
        item.strip().rstrip("/")
        for item in os.environ.get("CORS_ORIGINS", "").split(",")
        if item.strip()
    )

    return ServerSettings(
        app_name=os.environ.get("APP_NAME", "Ankit Roy Print Hub"),
        app_env=app_env,
        base_url=base_url,
        database_path=Path(os.environ.get("DATABASE_PATH", "./server_data/ankit_roy_print.db")),
        upload_dir=Path(upload_dir_raw),
        secret_key=secret_key,
        admin_mobile=admin_mobile,
        admin_password=os.environ.get("ADMIN_PASSWORD", "ChangeMeAdmin!123"),
        admin_name=os.environ.get("ADMIN_NAME", "Ankit Roy"),
        admin_email=admin_email,
        razorpay_key_id=os.environ.get("RAZORPAY_KEY_ID", "").strip(),
        razorpay_key_secret=os.environ.get("RAZORPAY_KEY_SECRET", "").strip(),
        razorpay_webhook_secret=os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip(),
        notification_webhook_url=os.environ.get("NOTIFICATION_WEBHOOK_URL", "").strip(),
        file_ttl_minutes=max(5, int(os.environ.get("FILE_TTL_MINUTES", "60"))),
        agent_release_version=os.environ.get("AGENT_RELEASE_VERSION", "2.0.1"),
        agent_download_url=os.environ.get("AGENT_DOWNLOAD_URL", "").strip() or "https://github.com/J0rd0n9386/ankit-roy-print-hub/releases/download/v2.0.1/Ankit_Roy_Print_Agent.zip",
        agent_sha256=os.environ.get("AGENT_SHA256", "").strip().lower(),
        agent_update_signature=os.environ.get("AGENT_UPDATE_SIGNATURE", "").strip(),
        platform_upi_id=os.environ.get("PLATFORM_UPI_ID", "").strip(),
        platform_upi_name=os.environ.get("PLATFORM_UPI_NAME", "Ankit Roy Print Hub").strip() or "Ankit Roy Print Hub",
        database_url=database_url,
        cors_origins=cors_origins,
        bootstrap_shop_name=os.environ.get("BOOTSTRAP_SHOP_NAME", "").strip(),
        bootstrap_shop_owner=os.environ.get("BOOTSTRAP_SHOP_OWNER", "").strip(),
        bootstrap_shop_mobile=os.environ.get("BOOTSTRAP_SHOP_MOBILE", "").strip(),
        bootstrap_shop_password=os.environ.get("BOOTSTRAP_SHOP_PASSWORD", ""),
        bootstrap_shop_free_days=max(0, int(os.environ.get("BOOTSTRAP_SHOP_FREE_DAYS", "30") or "30")),
    )
