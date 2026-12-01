# Implementation Walkthrough — Ankit Roy Print (Cloud Print SaaS)

> **Scope Completed:** Phases 0 through 6 (Audit & Plan, Security & Stability, Print Features & Health, WebSocket/Tray/Auto-Update/Packaging, Bilingual Website with UPI Option, Admin Panel/Staff/Notifications, CI/Backups/Docs), verified with `pytest`, `ruff`, PyInstaller build, and live localhost browser testing at `1280x800` and `375x812`.

---

## 1. Before vs. After Behavior

| Area | Before (`Azad Print Agent.exe` v1.0.2) | After (**Ankit Roy Print** v2.0.0) |
|---|---|---|
| **Branding & Data Dir** | `"Azad Print"`, `%LOCALAPPDATA%\AzadPrintAgent\`, `Azad Print Agent.lnk` | `"Ankit Roy Print"`, `%LOCALAPPDATA%\AnkitRoyPrintAgent\` with automatic migration of history, config & printed files |
| **Secrets & Razorpay** | Plaintext `AGENT_TOKEN` & `RAZORPAY_KEY_SECRET` in `config.json` and exposed to WebView JS | `AGENT_TOKEN` encrypted via Windows DPAPI (`dpapi:...`); `RAZORPAY_KEY_SECRET` strictly server-side; zero secrets in JS bridge |
| **Agent Desktop UI** | Remote `/agent_ui.html` executed inside privileged `AppBridge` (`os.startfile`) | Bundled local UI (`agent/ui/`) + canonical `DAILY_PRINTS_DIR` path confinement + rotating `agent.log` + **Copy Diagnostics** button |
| **Sync & Idempotency** | Fixed `3s` polling, no timeouts on `update-status`, no PDF magic check, partial batch printing | WebSocket push + adaptive exponential backoff + jitter on heartbeat & downloads, `%PDF-` validation, WAL SQLite idempotency + sync retry queue |
| **Print Options & Health** | Only page range, color/mono, copies; failed blindly on printer errors | `duplex` (`none`/`long`/`short`), `paperSize` (`A4`/`A3`/`Legal`/`Letter`/`A5`), `orientation`, B&W/Color/A3 routing, Win32 health check -> `ON_HOLD` |
| **Auto-Update & Tray** | None (closing window stopped worker; external `api.qrserver.com` for QR) | Ed25519 signature + SHA-256 verified `/api/agent/version`, `pystray` system tray, offline local QR poster, Inno Setup + `Ankit_Roy_Print_Agent.zip` |
| **Customer Payments & Tenancy** | Public `/api/register-shop`; unknown server pricing/tenant isolation | Invite-only admin onboarding, server-calculated pricing (`0..1000`, 2 decimals) + rate snapshots + audit log, **UPI QR/Deep Link/UTR** + Razorpay + Counter, strict `shop_id` isolation |

---

## 2. Key Created & Modified Files

- **Docs & Config:** `audit.md`, `architecture.md`, `implementation_plan.md`, `walkthrough.md`, `README.md`, `DEPLOYMENT.md`, `THIRD_PARTY_NOTICES.md`, `pyproject.toml`, `requirements-server.txt` (pinned), `requirements-agent.txt` (pinned), `.env.example`, `.gitignore`, `render.yaml`, `.github/workflows/ci.yml`
- **Desktop Agent (`agent/`):** `__init__.py`, `__main__.py`, `paths.py`, `security.py`, `migrate.py`, `config.py`, `local_db.py`, `printer.py`, `qr_poster.py`, `sync_client.py`, `updater.py`, `tray.py`, `ui_host.py`, `ui/{index.html,styles.css,app.js}`, `assets/{SumatraPDF.exe,logo.ico,SUMATRAPDF_LICENSE.txt}`, `run_agent.py`, `AnkitRoyPrintAgent.spec`
- **Cloud Server & Web (`server/`):** `__init__.py`, `config.py`, `db.py`, `security.py`, `app.py`, `services/{__init__.py,pricing.py,files.py,payments.py,reports.py,notifications.py,ws_hub.py}`, `routes/{__init__.py,auth.py,admin.py,shop.py,agent.py,public.py}`, `web/{index.html,dashboard.html,admin.html,setup-account.html,styles.css,common.js}`
- **Installer, Scripts & Tests:** `installer/ankit_roy_print.iss`, `scripts/build_agent.ps1`, `scripts/backup_db.py`, `tests/conftest.py`, `tests/agent/*` (6 test modules), `tests/server/*` (6 test modules)

---

## 3. Verification Results

- **Linter (`ruff check agent server tests scripts`):** `All checks passed!` (`0` errors)
- **Automated Tests (`pytest -v`):** `26 passed` covering Windows DPAPI, `AzadPrintAgent` migration, SQLite WAL idempotency, SumatraPDF CLI flags + `"Microsoft Print to PDF"` health check, sync backoff/retry/`ON_HOLD`/file validation, Ed25519 + SHA-256 updater, hardened `AppBridge` & token-redacted diagnostics, invite-only onboarding, strict cross-tenant isolation, decimal rate validation & snapshot immutability, live Uvicorn + `AgentSyncWorker` UPI E2E flow with post-print auto-delete, Razorpay test-mode HMAC/webhook checks, Excel/CSV/PDF exports, SQLite online backup, and WebSocket push.
- **Windows Packaging (`scripts/build_agent.ps1`):**
  - Built `dist/Ankit Roy Print Agent.exe` (`SHA256: d97d6611ddd435978328b14ff16ddce0d7cfbf691e42301e48db158f1828c7db`)
  - Built `dist/Ankit_Roy_Print_Agent.zip` (`SHA256: 2be1c5b8dc5acc1503e2bedcea61573614df6c3f9ea402a7dce2e62eda47ad58`)
- **Live Localhost Browser Verification (`http://127.0.0.1:8000`):**
  - **1280x800 Desktop:** Verified landing page, Hindi/English toggle, Shop `ARP-1001` upload of `sample_print.pdf` (3 pages -> `₹7.50` -> 2 copies -> `₹15.00`), UPI QR + `upi://pay` deep link + UTR submission (`ARP-112BFD`), and Shop Dashboard verification (`PAYMENT_PENDING` -> `VERIFIED` / `QUEUED`).
  - **375x812 Mobile:** Verified `0` horizontal page overflow on both customer portal (`/?shop=ARP-1001`) and Shop Dashboard (`/dashboard.html`, with horizontal scroll contained inside `.table-scroll`), complete Hindi UI switch, accessible labels (`#statusFilter`, `#orderSearch`, `#repFrom`, `#repTo`), and `0` console/network errors.

### Browser Screenshots

**Desktop Shop Dashboard (1280x800):**
![Desktop Shop Dashboard 1280x800](docs/screenshots/desktop_dashboard_1280.png)

**Mobile Shop Dashboard in Hindi (375x812):**
![Mobile Shop Dashboard Hindi 375x812](docs/screenshots/mobile_dashboard_375_hi.png)
