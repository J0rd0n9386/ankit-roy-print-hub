"""Offline QR code and HTML-escaped A4 poster PDF generation for Ankit Roy Print."""

from __future__ import annotations

import base64
import html
import io
import os
import subprocess
import sys
from pathlib import Path

import qrcode

from agent.paths import AgentPaths
from agent.security import _CREATE_NO_WINDOW, get_startupinfo


def generate_qr_png_base64(payload: str) -> str:
    """Generate a high-contrast QR code PNG locally without calling external APIs."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=12,
        border=2,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1C2B4A", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def build_poster_html(
    *,
    shop_name: str,
    shop_id: str,
    shop_url: str,
    upi_id: str = "",
) -> str:
    """Render HTML-escaped A4 print poster branded for Ankit Roy Print."""
    b64_qr = generate_qr_png_base64(shop_url)
    esc_name = html.escape(shop_name or "Ankit Roy Print Shop")
    esc_id = html.escape(shop_id)
    esc_url = html.escape(shop_url)
    upi_badge = (
        f'<div class="upi-badge">UPI Accepted: {html.escape(upi_id)}</div>' if upi_id.strip() else ""
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>{esc_name} - Ankit Roy Print QR Poster</title>
    <style>
        @page {{ size: A4 portrait; margin: 10mm; }}
        * {{ box-sizing: border-box; font-family: 'Segoe UI', Tahoma, sans-serif; }}
        body {{ margin: 0; padding: 24px 18px; text-align: center; color: #1C2B4A; background: #ffffff; }}
        .poster-card {{ border: 6px double #1C2B4A; border-radius: 20px; padding: 28px 24px; max-width: 650px; margin: 0 auto; }}
        .header-pill {{ display: inline-block; background: #AF3327; color: #ffffff; font-size: 13px; font-weight: 800; padding: 7px 24px; border-radius: 30px; letter-spacing: 1.5px; text-transform: uppercase; }}
        h1 {{ font-size: 34px; font-weight: 800; color: #1C2B4A; margin: 16px 0 6px 0; text-transform: uppercase; }}
        .subtitle {{ font-size: 16px; font-weight: 600; color: #56637C; margin: 0 0 20px 0; }}
        .qr-frame {{ background: #F4F6FA; border: 3.5px solid #1C2B4A; border-radius: 18px; padding: 16px; display: inline-block; margin-bottom: 16px; }}
        .qr-frame img {{ width: 280px; height: 280px; display: block; border-radius: 10px; }}
        .shop-badge {{ font-size: 19px; font-weight: 800; font-family: monospace; background: #E9EDF3; color: #1C2B4A; padding: 10px 22px; border-radius: 10px; display: inline-block; border: 1.5px dashed #1C2B4A; margin-bottom: 10px; }}
        .upi-badge {{ font-size: 14px; font-weight: 700; color: #0F766E; background: #CCFBF1; padding: 6px 16px; border-radius: 8px; display: inline-block; margin-bottom: 16px; }}
        .url-note {{ font-size: 11px; color: #64748B; word-break: break-all; margin-bottom: 14px; }}
        .instruction-grid {{ display: flex; justify-content: space-between; gap: 12px; margin-top: 12px; padding-top: 18px; border-top: 2px dashed #CBD3DF; text-align: left; }}
        .step-card {{ flex: 1; background: #FAFBFD; border: 1.5px solid #E2E8F0; border-radius: 10px; padding: 12px 14px; }}
        .step-num {{ font-size: 12px; font-weight: 800; color: #AF3327; text-transform: uppercase; margin-bottom: 4px; }}
        .step-title {{ font-size: 14px; font-weight: 700; color: #1C2B4A; margin-bottom: 3px; }}
        .step-desc {{ font-size: 11.5px; color: #64748B; line-height: 1.4; }}
        .footer-note {{ margin-top: 22px; font-size: 12px; font-weight: 700; color: #475569; }}
    </style>
</head>
<body>
    <div class="poster-card">
        <div class="header-pill">SELF-SERVICE CLOUD PRINTING</div>
        <h1>{esc_name}</h1>
        <p class="subtitle">यहाँ मोबाइल से स्कैन करके सीधे अपना PDF / फोटो प्रिंट निकालें | Scan &amp; Print Instantly</p>
        <div class="qr-frame"><img src="data:image/png;base64,{b64_qr}" alt="Store QR Code" /></div>
        <br>
        <div class="shop-badge">STORE ID: {esc_id}</div>
        <br>
        {upi_badge}
        <div class="url-note">{esc_url}</div>
        <div class="instruction-grid">
            <div class="step-card"><div class="step-num">Step 1</div><div class="step-title">Scan QR</div><div class="step-desc">फोन कैमरा से QR स्कैन करें।</div></div>
            <div class="step-card"><div class="step-num">Step 2</div><div class="step-title">Upload &amp; Pay</div><div class="step-desc">PDF चुनें, UPI या काउंटर से भुगतान करें।</div></div>
            <div class="step-card"><div class="step-num">Step 3</div><div class="step-title">Collect Print</div><div class="step-desc">काउंटर से तुरंत प्रिंट लें!</div></div>
        </div>
        <div class="footer-note">Powered by Ankit Roy Print</div>
    </div>
</body>
</html>"""


def _find_edge_binary() -> str | None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%PROGRAMFILES(X86)%\Microsoft\Edge\Application\msedge.exe"),
    ]
    return next((p for p in candidates if os.path.exists(p)), None)


def generate_qr_poster_pdf(
    *,
    paths: AgentPaths,
    server_url: str,
    shop_id: str,
    shop_name: str,
    upi_id: str = "",
    shop_slug: str = "",
    output_dir: Path | None = None,
    open_output: bool = True,
) -> dict[str, object]:
    """Generate offline QR poster HTML and convert to PDF on Desktop when Edge is present."""
    clean_sid = (shop_id or "").strip().upper()
    if not clean_sid:
        return {"success": False, "message": "कृपया पहले दुकान लॉगिन करें! (Please login first.)"}

    safe_shop = "".join(c for c in (shop_name or "Ankit_Roy_Print_Shop") if c.isalnum() or c in (" ", "_", "-")).strip()
    safe_shop = (safe_shop or "Ankit_Roy_Print_Shop").replace(" ", "_")
    target_dir = output_dir or (Path.home() / "Desktop")
    target_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = target_dir / f"{safe_shop}_QR_Poster.pdf"
    poster_html_path = paths.data_dir / "qr_poster.html"

    slug_or_id = (shop_slug or "").strip() or clean_sid
    shop_url = f"{server_url.rstrip('/')}/p/{slug_or_id}"
    html_content = build_poster_html(
        shop_name=shop_name or "Ankit Roy Print Shop",
        shop_id=clean_sid,
        shop_url=shop_url,
        upi_id=upi_id,
    )
    poster_html_path.write_text(html_content, encoding="utf-8")

    edge_bin = _find_edge_binary()
    if edge_bin:
        cmd = [
            edge_bin,
            "--headless",
            "--disable-gpu",
            f"--print-to-pdf={pdf_path}",
            str(poster_html_path),
        ]
        try:
            subprocess.run(
                cmd,
                capture_output=True,
                check=True,
                timeout=20,
                startupinfo=get_startupinfo(),
                creationflags=_CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except Exception:
            pass

    if pdf_path.exists():
        if open_output and sys.platform == "win32":
            try:
                os.startfile(str(pdf_path))
            except OSError:
                pass
        return {
            "success": True,
            "message": f"QR poster PDF saved: {pdf_path.name}",
            "pdfPath": str(pdf_path),
        }

    if open_output and sys.platform == "win32":
        try:
            os.startfile(str(poster_html_path))
        except OSError:
            pass
    return {
        "success": True,
        "message": "QR poster HTML generated!",
        "pdfPath": str(poster_html_path),
    }
