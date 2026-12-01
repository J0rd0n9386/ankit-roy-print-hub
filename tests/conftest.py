"""Shared pytest fixtures for Ankit Roy Print agent and server tests."""

from __future__ import annotations

import io
from pathlib import Path

import pikepdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from server.app import create_app
from server.config import ServerSettings


def make_pdf_bytes(num_pages: int = 1) -> bytes:
    """Create a valid in-memory PDF with `num_pages` blank pages."""
    pdf = pikepdf.Pdf.new()
    for _ in range(num_pages):
        pdf.add_blank_page(page_size=(595, 842))
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def make_png_bytes() -> bytes:
    """Create a valid in-memory PNG image."""
    img = Image.new("RGB", (200, 200), color=(28, 43, 74))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def test_settings(tmp_path: Path) -> ServerSettings:
    return ServerSettings(
        app_name="Ankit Roy Print",
        app_env="testing",
        base_url="http://testserver",
        database_path=tmp_path / "test_server.db",
        upload_dir=tmp_path / "uploads",
        secret_key="test-secret-key-at-least-32-bytes-long-1234",
        admin_mobile="9999999999",
        admin_password="AdminPassword!123",
        admin_name="Ankit Roy",
        razorpay_key_id="rzp_test_key_id",
        razorpay_key_secret="rzp_test_secret_value",
        razorpay_webhook_secret="rzp_test_webhook_secret",
        notification_webhook_url="",
        file_ttl_minutes=60,
        agent_release_version="2.0.0",
        agent_download_url="https://example.com/AnkitRoyPrintAgent.exe",
        agent_sha256="a" * 64,
    )


@pytest.fixture()
def client(test_settings: ServerSettings) -> TestClient:
    app = create_app(test_settings)
    with TestClient(app) as c:
        yield c
