"""Environment-driven settings for the Ankit Roy Print backend server."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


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


def load_settings() -> ServerSettings:
    """Load runtime server settings from environment variables."""
    app_env = os.environ.get("APP_ENV", "development").strip().lower()
    secret_key = os.environ.get("SECRET_KEY", "dev-only-insecure-secret-change-me-32bytes")
    if app_env == "production" and (
        len(secret_key) < 32 or "change-me" in secret_key or "dev-only" in secret_key
    ):
        raise RuntimeError("SECRET_KEY must be a strong 32+ char secret in production")

    base_url = os.environ.get("BASE_URL", "http://127.0.0.1:8000").strip().rstrip("/")
    if app_env == "production":
        origin = urlsplit(base_url)
        if (origin.scheme != "https" or not origin.hostname or origin.username or origin.password
                or origin.path or origin.query or origin.fragment or origin.hostname in {"localhost", "127.0.0.1", "::1"}):
            raise RuntimeError("BASE_URL must specify the production HTTPS origin")
        required = ("ADMIN_MOBILE", "ADMIN_PASSWORD")
        for name in required:
            if not os.environ.get(name, "").strip():
                raise RuntimeError(f"{name} is required in production")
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

    return ServerSettings(
        app_name=os.environ.get("APP_NAME", "Ankit Roy Print Hub"),
        app_env=app_env,
        base_url=base_url,
        database_path=Path(os.environ.get("DATABASE_PATH", "./server_data/ankit_roy_print.db")),
        upload_dir=Path(os.environ.get("UPLOAD_DIR", "./server_data/uploads")),
        secret_key=secret_key,
        admin_mobile=os.environ.get("ADMIN_MOBILE", "9999999999").strip(),
        admin_password=os.environ.get("ADMIN_PASSWORD", "ChangeMeAdmin!123"),
        admin_name=os.environ.get("ADMIN_NAME", "Ankit Roy"),
        razorpay_key_id=os.environ.get("RAZORPAY_KEY_ID", "").strip(),
        razorpay_key_secret=os.environ.get("RAZORPAY_KEY_SECRET", "").strip(),
        razorpay_webhook_secret=os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip(),
        notification_webhook_url=os.environ.get("NOTIFICATION_WEBHOOK_URL", "").strip(),
        file_ttl_minutes=max(5, int(os.environ.get("FILE_TTL_MINUTES", "60"))),
        agent_release_version=os.environ.get("AGENT_RELEASE_VERSION", "2.0.0"),
        agent_download_url=os.environ.get("AGENT_DOWNLOAD_URL", "").strip(),
        agent_sha256=os.environ.get("AGENT_SHA256", "").strip().lower(),
        agent_update_signature=os.environ.get("AGENT_UPDATE_SIGNATURE", "").strip(),
        platform_upi_id=os.environ.get("PLATFORM_UPI_ID", "").strip(),
        platform_upi_name=os.environ.get("PLATFORM_UPI_NAME", "Ankit Roy Print Hub").strip() or "Ankit Roy Print Hub",
    )
