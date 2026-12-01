# Implementation Plan — Ankit Roy Print (Cloud Print SaaS)

> **Reference Artifacts:** [audit.md](file:///c:/Users/ANKIT/Downloads/Ankit-Roy%20print%20Automation/audit.md) | [architecture.md](file:///c:/Users/ANKIT/Downloads/Ankit-Roy%20print%20Automation/architecture.md)  
> **Reference Binary:** `C:\Users\ANKIT\Downloads\Azad_Print_Agent\Azad_Print_Agent\Azad Print Agent.exe` (`v1.0.2`)

---

## 0. Explicit Assumptions & Remaining Open Questions

### Assumptions (Grounded in Brief + `Azad Print Agent.exe` Audit)
1. **No Existing Server Source in Workspace:** Because the Render backend repo is unavailable locally, we design a full-featured backend & web platform matching the recovered `/api/shop/*` & `/api/agent/*` API contract while enforcing all new security, tenant-isolation, pricing-snapshot, and invite-only rules.
2. **Customer Payment Modes (Updated with UPI):** Customers get **UPI Direct / Dynamic QR (`upi://pay?...`)** (configured with the shopkeeper's UPI VPA & verified via UTR in the shop queue), **Pay at Counter**, and **Razorpay Online** (server-side test/live keys via env vars, zero secrets in the desktop agent).
3. **Printable Formats:** PDF natively + common images (`JPG`/`PNG`) converted server-side to PDF for accurate page counting and silent SumatraPDF printing.
4. **Languages:** Bilingual **Hindi + English** across Customer Web, Shop Dashboard, Admin Panel, and Desktop Agent UI.
5. **Revenue Model:** Subscription plans (existing `1m`/`3m`/`6m`/`1y` structure) managed by Ankit Roy via Admin Panel + Razorpay plan renewal.

### Open Questions (`[TODO-OWNER]`)
1. Confirm whether an existing backend repo should replace the new server or if the new backend replaces `https://cloud-print-systrm.onrender.com` on Render.
2. Confirm preferred backend stack (**Python FastAPI** vs. **Node.js Express**) if hosting preference matters for Render.
3. Confirm whether platform-collected Razorpay payouts / per-order platform commission (Razorpay Route) will be added later or if shop subscription plans + shopkeeper direct UPI/counter/Razorpay suffice at launch.

---

## 1. Phase-by-Phase Execution Plan (P1–P6)

### Phase 1 — Rebranding, Security & Stability Foundation
- **Rough Effort:** ~1.5–2 days
- **Tasks:**
  1. Rebrand **Azad Print** -> **Ankit Roy Print** across exe metadata, window title, shortcut (`Ankit Roy Print Agent.lnk`), offline fallback, QR poster, and docs; implement automatic migration `%LOCALAPPDATA%\AzadPrintAgent` -> `%LOCALAPPDATA%\AnkitRoyPrintAgent`.
  2. Refactor monolithic `agent_gui.py` into `agent/` package (`paths.py`, `migrate.py`, `security.py`, `config.py`, `local_db.py`, `printer.py`, `qr_poster.py`, `sync_client.py`, `ui_host.py`).
  3. Encrypt `AGENT_TOKEN` & sensitive credentials with Windows DPAPI; strip `RAZORPAY_KEY_SECRET` completely from client config & JS bridge; remove public self-registration (`/api/register-shop`).
  4. Replace remote `/agent_ui.html` execution with bundled local UI (`agent/ui/`), add path-traversal guard on `open_order_file`/`reprint_order`, and move blocking network/print calls off the UI thread.
  5. Upgrade SQLite to WAL mode + `busy_timeout`, add `print_jobs_idempotency` table, enforce HTTP timeouts + exponential backoff + magic-byte `%PDF-` download validation + atomic `temp_downloads/` staging + structured rotating logs.
  6. Replace `api.qrserver.com` with offline local QR generation and fix PowerShell shortcut + QR HTML escaping.
  7. Build secure backend foundation (`server/`): invite-only shop provisioning + first-login password setup, hashed passwords (`argon2`/`scrypt`), rate-limited auth, strict `shop_id` isolation, expiring signed file URLs + auto-deletion, server-authoritative pricing (`0..1000`, 2 decimals) + `rate_audit_logs` + immutable order `rate_*_snapshot`, UPI VPA & Razorpay server-only verification.
  8. Bundle `SumatraPDF.exe` + `logo.ico` + GPLv3 notice (`THIRD_PARTY_NOTICES.md` and UI About dialog).
- **Files to Touch:** `agent/*`, `server/*`, `THIRD_PARTY_NOTICES.md`, `tests/agent/*`, `tests/server/*`.
- **DB / API Changes:** Cloud schema (`users`, `shops`, `shop_invites`, `rate_audit_logs`, `plans`, `subscription_payments`, `orders`, `order_files`); local `print_jobs_idempotency`; disable public `/api/register-shop`; add `GET /api/agent/files/{file_id}` signed token endpoint.
- **Tests:** DPAPI round-trip, `AzadPrintAgent` migration, heartbeat backoff (`401`/`403`/`503`), idempotent print recovery, invalid PDF rejection, cross-tenant `403/404` isolation, rate snapshot immutability, Razorpay test-mode HMAC signature verification.
- **Risks:** Breaking older cached agent sessions (`401` handled cleanly via re-login UI); SQLite migration locking on existing `local_history.db` (mitigated via backup before alter).
- **Acceptance Criteria:** Zero plaintext secrets on disk or in JS bridge; all tests pass; `Microsoft Print to PDF` test print succeeds end-to-end; existing `AzadPrintAgent` history migrates intact.

---

### Phase 2 — Print Features & Printer Health
- **Rough Effort:** ~1 day
- **Tasks:**
  1. Implement `Win32_Printer` health checks (`PrinterStatus`, `WorkOffline`, `DetectedErrorState`) prior to job dispatch.
  2. Add `ON_HOLD` status (agent + server) with UI alert and one-click retry/resume when printer recovers.
  3. Extend SumatraPDF `-print-settings` for duplex (`simplex`, `duplexshort`, `duplexlong`), paper size (`A4`, `A3`, `Letter`), and orientation (`portrait`, `landscape`).
  4. Add per-shop multi-printer routing (default printer, B&W printer, Color printer, A3 printer) while always preserving `"Windows Default Printer"`.
- **Files to Touch:** `agent/printer.py`, `agent/sync_client.py`, `agent/local_db.py`, `agent/ui/*`, `server/*`, `tests/agent/test_printer.py`.
- **DB / API Changes:** Add `duplex_mode`, `paper_size`, `orientation`, `hold_reason`, `printer_assigned` to `orders` and `print_history`; add `ON_HOLD` in `/api/agent/update-status` and resume endpoint.
- **Tests:** Mocked Win32 offline/paper-out -> `ON_HOLD` -> resume; CLI flag verification (`duplexlong,paper=A4,landscape,color,2x`); multi-printer routing unit tests; live `"Microsoft Print to PDF"` smoke test.
- **Risks:** Printer driver differences on duplex/tray naming (mitigated by SumatraPDF standard settings flags + fallback to printer default).
- **Acceptance Criteria:** Offline/error printer pauses jobs in `ON_HOLD` instead of losing orders; duplex/paper/orientation and routing dispatch accurately.

---

### Phase 3 — Agent Upgrade (WebSocket, Tray, Auto-Update, Installer)
- **Rough Effort:** ~1–1.5 days
- **Tasks:**
  1. Add WebSocket client (`wss://.../ws/agent`) to receive instant `NEW_JOB` / `RATE_UPDATED` / `STATUS_CHANGED` events with automatic fallback to adaptive polling.
  2. Add Windows system tray mode (minimize to tray on close, status badge, pause/resume queue, open window, quit).
  3. Implement SHA-256 + manifest-signed auto-updater checking `/api/agent/version`.
  4. Add PyInstaller spec (`AnkitRoyPrintAgent.spec`), Inno Setup installer script (`installer/ankit_roy_print.iss`), and build script producing `Ankit_Roy_Print_Agent.zip` & setup `.exe` with GPLv3 license page.
- **Files to Touch:** `agent/ws_client.py`, `agent/tray.py`, `agent/updater.py`, `server/ws_hub.py`, `installer/*`, `scripts/build_agent.ps1`.
- **DB / API Changes:** `GET /api/agent/version`, `WS /ws/agent` authenticated via `x-agent-token` + `x-machine-id`.
- **Tests:** WebSocket disconnect fallback to polling; checksum mismatch rejection in updater; PyInstaller smoke build verification.
- **Risks:** Antivirus false positives on unsigned PyInstaller binaries (document Authenticode signing step for release).
- **Acceptance Criteria:** Instant WebSocket job trigger (<1s), clean tray lifecycle, verified auto-update check, reproducible `Ankit Roy Print Agent.exe` build + installer script.

---

### Phase 4 — Customer & Shopkeeper Website (with UPI Option)
- **Rough Effort:** ~2 days
- **Tasks:**
  1. Build mobile-first bilingual (**Hindi + English**) UI for Landing Page, Customer QR Flow (`/?shop=<SHOP_ID>`), and Shopkeeper Dashboard.
  2. **Customer Flow:** Multi-file PDF/image upload, automatic page detection, print options (B&W/Color, copies, page range, duplex, paper size, orientation), **live server-calculated price**, three payment options: **UPI Direct QR / Deep Link + UTR submission**, **Razorpay Online**, and **Pay at Counter**, plus live order status tracking.
  3. **Shopkeeper Dashboard:** Live order queue, one-click **UPI UTR & Counter payment verification**, **Rate & UPI Settings** (B&W/Color/duplex/A3 rates + `upi_id` + audit history), date-range analytics with **Excel (`.xlsx`) & printable PDF report export**, desktop QR poster download.
- **Files to Touch:** `web/*`, `server/routes/public.py`, `server/routes/shop.py`, `server/services/pricing.py`, `server/services/reports.py`, `tests/server/test_customer_upi_flow.py`.
- **DB / API Changes:** `POST /api/public/shops/{shopId}/quote`, `POST /api/public/shops/{shopId}/orders`, `POST /api/public/orders/{orderCode}/submit-upi`, `GET /api/public/orders/{orderCode}`, `GET /api/shop/reports/export?format=xlsx|csv`.
- **Tests:** Live quote vs. order snapshot parity, UPI URI & UTR validation, Excel export readability (`openpyxl`), tenant isolation on reports/orders.
- **Risks:** Mobile browser camera/UPI intent compatibility (mitigated by showing both `upi://pay` deep link button AND embedded QR + manual UPI ID copy + UTR field).
- **Acceptance Criteria:** Full customer upload -> server price -> UPI/Counter/Razorpay -> print -> report export works end-to-end in Hindi & English.

---

### Phase 5 — Platform Owner Admin Panel & Business Features
- **Rough Effort:** ~1–1.5 days
- **Tasks:**
  1. Build **Platform Owner (Ankit Roy) Admin Panel (`/admin`)**: invite-only cybercafe onboarding (creates shop + one-time first-login password setup link), enable/disable/renew shops, machine-ID reset, subscription plan management, platform-wide metrics & audit viewer.
  2. Build **First-Login Password Setup Page (`/setup-account`)** for invited shopkeepers.
  3. Add **Shop Staff Roles** (`SHOPKEEPER` vs. `STAFF` operator permissions) and **Notification Hooks** (WhatsApp/SMS webhook/template dispatcher for order ready / renewal reminders, plus billing history).
- **Files to Touch:** `server/routes/admin.py`, `server/routes/auth.py`, `server/services/notifications.py`, `web/admin.html`, `web/setup-account.html`, `tests/server/test_admin_onboarding.py`.
- **DB / API Changes:** Admin routes (`/api/admin/shops`, `/api/admin/shops/{id}/invite`, `/api/admin/shops/{id}/status`, `/api/admin/shops/{id}/renew`, `/api/admin/shops/{id}/reset-machine`, `/api/admin/overview`), `POST /api/auth/setup-password`, `POST/DELETE /api/shop/staff`.
- **Tests:** Public signup blocked (`403`); invite link single-use expiry; staff privilege escalation blocked (`403` on rate/billing changes); admin shop disable immediately blocks agent heartbeat (`DISABLED`).
- **Risks:** Invite link leakage (mitigated by 24h TTL, single-use hashed token, and admin re-issue).
- **Acceptance Criteria:** Only Ankit Roy can onboard cybercafes; shopkeeper sets password via link; staff cannot touch rates/billing; admin controls shop lifecycle live.

---

### Phase 6 — Production Hardening, CI/CD & Operations
- **Rough Effort:** ~0.5–1 day
- **Tasks:**
  1. Add `.github/workflows/ci.yml` running backend & agent unit/integration tests, linter, and PyInstaller bundle smoke check.
  2. Add structured telemetry/health endpoints (`/healthz`, `/readyz`), backup/restore scripts, `render.yaml` / `Dockerfile` / `.env.example`, and production deployment & GPLv3 compliance docs (`DEPLOYMENT.md`).
- **Files to Touch:** `.github/workflows/ci.yml`, `render.yaml`, `.env.example`, `scripts/backup_db.py`, `DEPLOYMENT.md`, `README.md`.
- **Tests:** Full CI test run (`pytest`), clean DB backup/restore verification, health check endpoint verification.
- **Acceptance Criteria:** Entire test suite passes cleanly; deployment, backup, and build steps are documented and reproducible.
