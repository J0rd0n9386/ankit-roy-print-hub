"""Tests for offline QR poster generation (XSS escaping & branding) and SHA-256 updater."""

from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import patch

import pytest

from agent.paths import resolve_paths
from agent.qr_poster import build_poster_html, generate_qr_poster_pdf
from agent.updater import download_and_verify_update


def test_qr_poster_is_offline_escaped_and_rebranded(tmp_path: Path) -> None:
    html_out = build_poster_html(
        shop_name="<script>alert(1)</script> Print",
        shop_id="ARP-1001",
        shop_url="https://print.ankitroy.in/?shop=ARP-1001",
        upi_id="roy@okaxis",
    )
    assert "api.qrserver.com" not in html_out
    assert "Azad Print" not in html_out
    assert "Powered by Ankit Roy Print" in html_out
    assert "<script>alert(1)</script>" not in html_out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_out
    assert "data:image/png;base64," in html_out

    paths = resolve_paths(local_app_data=tmp_path, bundle_dir=tmp_path)
    paths.ensure_dirs()
    with patch("agent.qr_poster._find_edge_binary", return_value=None):
        res = generate_qr_poster_pdf(
            paths=paths,
            server_url="https://print.ankitroy.in",
            shop_id="ARP-1001",
            shop_name="Roy Cafe",
            upi_id="roy@okaxis",
            output_dir=tmp_path,
            open_output=False,
        )
    assert res["success"] is True
    assert (paths.data_dir / "qr_poster.html").is_file()


def test_updater_verifies_sha256_and_rejects_mismatch(tmp_path: Path) -> None:
    payload = b"valid-agent-binary-bytes"
    good_sha = hashlib.sha256(payload).hexdigest()

    class _StreamResp:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def iter_content(self, chunk_size: int = 65536):
            yield payload

    with patch("agent.updater.requests.get", return_value=_StreamResp()):
        out = download_and_verify_update("https://example.test/app.exe", good_sha, tmp_path / "app.exe")
        assert out.read_bytes() == payload

        with pytest.raises(ValueError, match="SHA-256 mismatch"):
            download_and_verify_update("https://example.test/app.exe", "0" * 64, tmp_path / "bad.exe")
