# Ankit Roy Print — Cloud Print SaaS

**Ankit Roy Print** is a multi-tenant Cloud Print SaaS platform for cybercafes and xerox shops, built around:

1. **Cloud Server (`server/`) & Web Frontend (`web/`)** — FastAPI + WebSockets + Argon2 + SQLite (WAL) serving a Next.js App Router + `shadcn/ui` + MagicUI + Aceternity static export (`web/out/`):
   - **Customer QR Flow (`/?shop=<SHOP_CODE>`):** Bilingual (Hindi + English) mobile-first upload (`PDF`, `JPG`, `PNG`), automatic page count, live server-side quote, **UPI Direct QR + `upi://pay` Deep Link + UTR verification**, **Pay at Counter**, **Razorpay Online**, and live order tracker.
   - **Shopkeeper & Staff Dashboard (`/dashboard/`):** Live queue, one-click UPI UTR & counter verification, shopkeeper rate settings (`0–1000`, max 2 decimals) + rate-change audit log, immutable per-order price snapshots, staff operator management, date-range reports with **Excel (`.xlsx`)**, **CSV**, and **Print PDF** export.
   - **Platform Owner Admin Panel (`/admin/`) & Invite Setup (`/setup-account/`):** Invite-only cybercafe onboarding (`Ankit Roy`), one-time first-login password links, enable/disable/renew shops, machine-ID unbind, plan management, platform-wide metrics.
2. **Windows Print Agent (`agent/`)** — Python 3.14, PyWebView (Edge WebView2), Windows DPAPI secret encryption, WAL SQLite idempotency, Win32 printer health monitoring (`ON_HOLD`), multi-printer routing, silent `SumatraPDF.exe` printing (duplex, paper size, orientation), WebSocket push with exponential-backoff polling fallback, system tray, offline QR poster generation, automatic migration from `%LOCALAPPDATA%\AzadPrintAgent\` -> `%LOCALAPPDATA%\AnkitRoyPrintAgent\`.

## Quick Start (Local Development)

```powershell
# 1. Create venv and install Python packages
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-server.txt -r requirements-agent.txt pytest ruff

# 2. Build Next.js + shadcn/ui static frontend (served automatically by FastAPI)
cd web
npm ci
npm run build
cd ..

# 3. Run Cloud Server + Website
.\.venv\Scripts\uvicorn.exe server.app:app --reload --port 8000

# 3. Run Windows Desktop Print Agent (in another terminal)
$env:ARP_SERVER_URL = "http://127.0.0.1:8000"
.\.venv\Scripts\python.exe run_agent.py

# 4. Run full test suite
.\.venv\Scripts\pytest.exe
```

## Packaging & License Compliance
- Build Windows executable & zip (`dist/Ankit Roy Print Agent.exe` + `dist/Ankit_Roy_Print_Agent.zip`): `.\scripts\build_agent.ps1`
- Installer script: `installer\ankit_roy_print.iss` (Inno Setup)
- Third-party GPLv3 compliance: see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [DEPLOYMENT.md](DEPLOYMENT.md).
