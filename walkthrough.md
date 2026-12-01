# Implementation Walkthrough — Ankit Roy Print (Cloud Print SaaS)

> **Scope Completed:** Phases 0 through 6 (Audit & Plan, Security & Stability, Print Features & Health, WebSocket/Tray/Auto-Update/Packaging, Bilingual Website with UPI Option, Admin Panel/Staff/Notifications, CI/Backups/Docs).

---

## 1. Key Implemented Changes

### Rebranding & Automatic Legacy Migration
- Renamed all user-facing branding, window title (`Ankit Roy Print Agent - Desktop Client`), desktop shortcut (`Ankit Roy Print Agent.lnk`), offline fallback, QR poster (`Powered by Ankit Roy Print`), PyInstaller output (`Ankit Roy Print Agent.exe`), and release zip (`Ankit_Roy_Print_Agent.zip`).
- Added automatic one-time migration (`agent/migrate.py`) from `%LOCALAPPDATA%\AzadPrintAgent\` -> `%LOCALAPPDATA%\AnkitRoyPrintAgent\`, preserving `local_history.db` and `daily_prints/`, stripping legacy plaintext `RAZORPAY_KEY_SECRET`, DPAPI-encrypting `AGENT_TOKEN`, and safely replacing `Azad Print Agent.lnk` without shell string interpolation.

### Phase 1 — Security & Stability
- **Windows DPAPI & Zero Client Secrets:** `agent/security.py` & `agent/config.py` encrypt `AGENT_TOKEN` via `CryptProtectData`/`CryptUnprotectData` (`dpapi:...`), write JSON atomically (`os.replace`), drop `.upper()` token mangling, and never expose secrets in `AppBridge.get_init_data()`. `RAZORPAY_KEY_SECRET` is strictly server-side (`server/config.py` + `server/services/payments.py`).
- **Bundled Local WebView UI:** `agent/ui_host.py` loads `agent/ui/index.html` locally instead of executing remote `/agent_ui.html` inside the privileged JS bridge, and constrains `open_order_file` / `reprint_order` to `DAILY_PRINTS_DIR` via `ensure_path_within`.
- **Reliable Sync & Idempotency:** `agent/local_db.py` uses WAL SQLite + `busy_timeout=5000` + `print_jobs_idempotency` + `pending_status_sync` tables; `agent/sync_client.py` adds exponential backoff, `502`/`503` cold-start status distinction, signed file downloads with `%PDF-` header verification, atomic `temp_downloads/` staging, and multi-file batch failure aborting before printing.
- **Offline QR Poster:** `agent/qr_poster.py` generates QR PNGs locally with `qrcode` and HTML-escapes shop data.
- **Invite-Only Auth & Tenant Isolation:** `POST /api/register-shop` returns `403`. `server/security.py` uses Argon2 (`argon2-cffi`), rate limiting (`SlidingWindowRateLimiter`), HMAC-signed session/file tokens, and strict `shop_id` enforcement across `server/routes/shop.py` and `server/routes/agent.py`.
- **Authoritative Pricing & Snapshots:** `server/services/pricing.py` validates rates `[0, 1000]` (max 2 decimals), records `rate_audit_logs`, counts real PDF pages (`pikepdf`), and snapshots rates into `orders`.

### Phase 2 — Print Features & Printer Health
- `agent/printer.py` performs pre-print `Win32_Printer` health inspection (`WorkOffline`, `PrinterStatus`, `DetectedErrorState`), places unready jobs into `ON_HOLD` (`agent/sync_client.py` + `server/routes/agent.py`), supports multi-printer routing (`PRINTER_BW`, `PRINTER_COLOR`, `PRINTER_A3`), and passes SumatraPDF `-print-settings` for `duplexlong`/`duplexshort`/`simplex`, `paper=A4|A3|Letter|Legal|A5`, `portrait`/`landscape`, `color`/`monochrome`, page ranges, and copies.

### Phase 3 — Real-Time Agent Upgrade & Packaging
- **WebSocket Push + Polling Fallback:** `server/services/ws_hub.py` (`/ws/agent`) + `agent/sync_client.py` push `NEW_JOB`, `HOLD_RESUMED`, `RATES_UPDATED`.
- **System Tray & Auto-Updater:** `agent/tray.py` (`pystray`) and `agent/updater.py` (SHA-256 verified release manifest).
- **Packaging & GPLv3 Notice:** `AnkitRoyPrintAgent.spec`, `scripts/build_agent.ps1`, `installer/ankit_roy_print.iss`, `THIRD_PARTY_NOTICES.md`, and `agent/assets/SUMATRAPDF_LICENSE.txt` (`SumatraPDF 3.6.1`, GPLv3).

### Phase 4 & 5 — Bilingual Web Portals (with UPI Option) & Admin Panel
- **Customer Portal (`server/web/index.html`, `server/routes/public.py`):** Hindi + English mobile-first UI supporting PDF/JPG/PNG upload, server page counting & live reprice, **UPI Direct QR + `upi://pay` Deep Link + UTR submission**, **Pay at Counter**, **Razorpay Online**, and live order tracking. Customer files are auto-deleted immediately upon `COMPLETED`/`CANCELLED` (`delete_order_files`) or TTL expiration (`purge_expired_files`).
- **Shopkeeper Dashboard (`server/web/dashboard.html`, `server/routes/shop.py`):** Live queue, one-click UPI UTR & counter verification, rate + UPI VPA settings with audit log, staff operator CRUD, and date-range reports with Excel (`.xlsx`), CSV, and print-PDF export (`server/services/reports.py`).
- **Platform Owner Admin Panel (`server/web/admin.html`, `server/web/setup-account.html`, `server/routes/admin.py`):** Invite-only shop creation generating single-use password setup links, enable/disable/renew, machine-ID reset, plans, and platform audit logs, plus notification logging/webhook dispatch (`server/services/notifications.py`).

### Phase 6 — Production Hardening, CI & Backups
- Added `.github/workflows/ci.yml`, `render.yaml`, `.env.example`, `scripts/backup_db.py`, `/healthz`, `/readyz`, `README.md`, and `DEPLOYMENT.md`.

---

## 2. Changed & Created Files

- **Docs & Config:** `audit.md`, `architecture.md`, `implementation_plan.md`, `walkthrough.md`, `README.md`, `DEPLOYMENT.md`, `THIRD_PARTY_NOTICES.md`, `pyproject.toml`, `requirements-server.txt`, `requirements-agent.txt`, `.env.example`, `.gitignore`, `render.yaml`, `.github/workflows/ci.yml`
- **Desktop Agent (`agent/`):** `__init__.py`, `__main__.py`, `paths.py`, `security.py`, `migrate.py`, `config.py`, `local_db.py`, `printer.py`, `qr_poster.py`, `sync_client.py`, `updater.py`, `tray.py`, `ui_host.py`, `ui/{index.html,styles.css,app.js}`, `assets/{SumatraPDF.exe,logo.ico,SUMATRAPDF_LICENSE.txt}`, `run_agent.py`, `AnkitRoyPrintAgent.spec`
- **Cloud Server & Web (`server/`):** `__init__.py`, `config.py`, `db.py`, `security.py`, `app.py`, `services/{__init__.py,pricing.py,files.py,payments.py,reports.py,notifications.py,ws_hub.py}`, `routes/{__init__.py,auth.py,admin.py,shop.py,agent.py,public.py}`, `web/{index.html,dashboard.html,admin.html,setup-account.html,styles.css,common.js}`
- **Installer & Scripts:** `installer/ankit_roy_print.iss`, `scripts/build_agent.ps1`, `scripts/backup_db.py`
- **Tests (`tests/`):** `conftest.py`, `agent/{test_local_db_idempotency.py,test_printer.py,test_qr_and_updater.py,test_security_migration.py,test_sync_client.py,test_ui_bridge.py}`, `server/{helpers.py,test_admin_and_agent_api.py,test_auth_and_tenant_isolation.py,test_customer_upi_and_razorpay.py,test_live_e2e.py,test_pricing_and_snapshots.py,test_reports_and_ws.py}`

---

## 3. Verification Results

- **Linter (`ruff check agent server tests scripts`):** `All checks passed!` (`0` errors)
- **Test Suite (`pytest -v`):** `24 passed` in `15.16s` covering DPAPI, legacy `AzadPrintAgent` migration, SQLite WAL idempotency, SumatraPDF CLI + `"Microsoft Print to PDF"` printer presence/health check, sync backoff/`ON_HOLD`/file validation, offline QR & SHA-256 updater, hardened `AppBridge`, invite-only onboarding, strict cross-tenant isolation, rate validation & price snapshot immutability, live Uvicorn + AgentSyncWorker UPI E2E flow with post-print auto-delete, Razorpay test-mode HMAC signature & webhook verification, Excel/CSV exports, SQLite backup, and WebSocket push.
- **Windows Packaging (`scripts/build_agent.ps1`):**
  - Built `dist/Ankit Roy Print Agent.exe` (`SHA256: f89ec99f8ce290fd85a1aae36815200389f88b2b14b3b0cf395c85b1ba6327d7`)
  - Built `dist/Ankit_Roy_Print_Agent.zip` (`SHA256: ff610386b2467fd7e4b010cd3cf60474e6c0f4725774a8056c71dfd392d3f20a`)
  - Verified bundled `assets\SumatraPDF.exe`, `assets\logo.ico`, `assets\SUMATRAPDF_LICENSE.txt`, and `ui\{index.html,app.js,styles.css}` inside the exe CArchive TOC.
