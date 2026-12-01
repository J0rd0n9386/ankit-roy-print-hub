# System Architecture — Ankit Roy Print (Cloud Print SaaS)

> **Status:** Phase 0 Architecture Baseline  
> **Legacy Reference:** `Azad Print Agent.exe` (`v1.0.2`, Python 3.14 PyInstaller bundle)  
> **Target Product Name:** **Ankit Roy Print**

---

## 1. High-Level System Overview

```mermaid
flowchart LR
    C["Customer Browser\n(QR Scan -> Upload -> Live Price -> Pay)"] -->|"HTTPS"| API["Cloud Server & API\n(Auth, Pricing, Tenant Isolation, Queue)"]
    S["Shopkeeper Web Dashboard\n(Rates, Queue, Reports, Billing)"] -->|"HTTPS"| API
    A["Platform Owner Admin Panel\n(Ankit Roy: Invite Shops, Plans, Renewals)"] -->|"HTTPS"| API
    API -->|"Signed Expiring URLs"| ST["Private File Storage\n(Auto-delete after print / TTL)"]
    API -->|"Webhooks & Order API"| RZP["Razorpay\n(Server-side Secrets Only)"]
    API <-->|"WSS Push + HTTPS Polling Fallback\n(x-agent-token, x-machine-id)"| AG["Windows Print Agent\n(Ankit Roy Print Agent)"]
    AG -->|"DPAPI + WAL SQLite"| LOC["%LOCALAPPDATA%\\AnkitRoyPrintAgent\\"]
    AG -->|"Silent CLI + Health Check"| SUM["SumatraPDF.exe (GPLv3)\n-> Shop Printers"]
```

---

## 2. As-Is Architecture (Observed in `Azad Print Agent.exe` v1.0.2)

### 2.1 Runtime Layout on Windows
- **Executable:** Single-file PyInstaller bundle (`python314.DLL`, `pywebview` / WebView2, `pythonnet`, `requests`, `bottle`, `jinja2`, `sqlite3`, `SumatraPDF.exe`, `logo.ico`).
- **Legacy Data Directory:** `%LOCALAPPDATA%\AzadPrintAgent\`
  - `config.json` — plaintext settings & credentials (`SHOP_ID`, `AGENT_TOKEN`, `SHOP_NAME`, `PHONE`, `RATE_BW`, `RATE_COLOR`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `SELECTED_PRINTER`, `SOUND_ENABLED`, `THEME`)
  - `local_history.db` — SQLite `print_history` table
  - `temp_downloads/` — created & cleaned every ~30m, currently unused
  - `daily_prints/` — stores downloaded PDFs for 24h (`86400s`) for reprint/open
  - `ui_cache.html` — cached copy of `/agent_ui.html`
  - `qr_poster.html` — generated HTML rendered to Desktop PDF via headless Microsoft Edge
- **Desktop Shortcut:** `~/Desktop/Azad Print Agent.lnk` recreated at launch via PowerShell COM `WScript.Shell`.
- **Machine Lock:** `(Get-CimInstance Win32_ComputerSystemProduct).UUID` normalized to `PC-<12-hex>`, fallback `PC-MAIN-NODE`.

### 2.2 Observed Agent -> Server HTTP API Contract (`SERVER_URL = https://cloud-print-systrm.onrender.com`)

| Endpoint | Method | Auth / Payload Sent by Agent | Expected Response / Behavior |
|---|---|---|---|
| `/agent_ui.html` | `GET` | None (`timeout=3`) | HTML UI string (`len > 500` cached to `ui_cache.html`) |
| `/api/register-shop` | `POST` | `{shopName, ownerName, phone, password, rateBw, rateColor, rzpKey, rzpSecret}` | `{success, shopId, agentToken, shopName}` (**Must be disabled/admin-only**) |
| `/api/shop/login` | `POST` | `{phone, password}` | `{success, shop: {shop_id, agent_token, shop_name, phone, rate_bw, rate_color, razorpay_key_id, razorpay_key_secret}}` |
| `/api/agent/heartbeat` | `POST` | Headers `x-agent-token`, `x-machine-id`; body `{shopId, token, machineId}` | `{expiresAt, shopName, phone, rateBw, rateColor, isExpired, status}`; `401`=`INVALID_TOKEN`, `403`=`DEVICE_LOCKED` |
| `/api/agent/pending-jobs` | `GET` | Same headers + query params `{shopId, token, machineId}` | JSON `list` of job objects (`id`/`order_id`, `order_code`, `filename`, `copies`, `color_mode`, `custom_pages`, `total_pages`/`pages`, `amount`/`price`, `payment_mode`/`mode`/`payment_id`, `print_status`/`status`) |
| `/uploads/<filename>` | `GET` | None (`timeout=30`) | Raw file bytes |
| `/api/agent/update-status` | `POST` | Same headers; body `{orderId, status, shopId, token}` | Updates order to `PRINTING`, `COMPLETED`, `FAILED`, or manual counter status |
| `/api/agent/update-credentials` | `POST` | Header `x-agent-token`; body `{shopId, token, rateBw, rateColor, rzpKey, rzpSecret}` | `{success, error}` |
| `/api/agent/plans` | `GET` | None (`timeout=5`) | `{plans: [{id, name, price, days, popular?}]}` |
| `/api/agent/create-renew-order` | `POST` | `{shopId, token, planId}` | Razorpay order details `[INFERRED]` |
| `/api/agent/verify-renew-order` | `POST` | `{shopId, token, planId, rzpOrderId, paymentId, signature}` | Verification result `[INFERRED]` |

> **Gap:** Cloud server implementation, database schema, storage mechanism, and customer web pages are **`[TODO-OWNER]`** (not in workspace).

---

## 3. Target Architecture — Ankit Roy Print

### 3.1 Multi-Tenant Governance & Roles (Authoritative Rules)

| Role | Identity | Capabilities & Isolation Boundary |
|---|---|---|
| **Platform Owner (Admin)** | Ankit Roy | Creates cybercafes (invite-only), issues first-login setup links/tokens, activates/disables/renews shops, manages subscription plans, views platform-wide analytics |
| **Shopkeeper** | Cybercafe Owner | Logs in (sets own password on first login), manages own shop's B&W/Color/extra rates, printers, queue, earnings & date-range reports. Strictly isolated by `shop_id` |
| **Shop Staff** *(Phase 5)* | Shop Operator | Scoped permissions within one `shop_id` (print queue & counter payment resolution, no billing/secret admin) |
| **Customer** | Walk-in / Online User | Scans `<server>/?shop=<SHOP_ID>`, uploads allowed file(s), selects options, sees **live server-calculated price**, pays (per owner payment decision), tracks status |

### 3.2 Core Data & Domain Model (Target Backend + Local SQLite)

#### Cloud Database Schema (Relational — SQLite/PostgreSQL compatible)
- `users`: `(id, role ['ADMIN'|'SHOPKEEPER'|'STAFF'], shop_id NULLABLE FK, name, mobile UNIQUE, password_hash, is_active, created_at)`
- `shops`: `(id, shop_code UNIQUE, shop_name, owner_name, mobile, city, status ['ACTIVE'|'OFF'], expires_at, rate_bw DECIMAL(7,2), rate_color DECIMAL(7,2), duplex_discount DECIMAL(7,2) DEFAULT 0, a3_multiplier DECIMAL(4,2) DEFAULT 2.0, upi_id, upi_display_name, agent_token_hash, machine_id, created_at, updated_at)`
- `shop_invites`: `(id, shop_id FK, token_hash UNIQUE, expires_at, used_at, created_by FK, created_at)` — one-time first-login password setup links
- `rate_audit_logs`: `(id, shop_id FK, changed_by FK, old_rate_bw, old_rate_color, new_rate_bw, new_rate_color, old_upi_id, new_upi_id, changed_at)`
- `plans`: `(id, code UNIQUE, name, days, price_inr, is_popular, is_active)`
- `subscription_payments`: `(id, shop_id FK, plan_id FK, rzp_order_id UNIQUE, rzp_payment_id, amount_inr, status ['CREATED'|'PAID'|'FAILED'], verified_at, created_at)`
- `orders`: `(id, shop_id FK, order_code UNIQUE, customer_name, customer_phone, payment_method ['UPI'|'RAZORPAY'|'COUNTER'], payment_status ['PENDING'|'VERIFIED'|'PAID'|'FAILED'], upi_utr, rzp_order_id, rzp_payment_id, print_status, copies, color_mode, duplex_mode, paper_size, orientation, custom_pages, total_pages, rate_bw_snapshot, rate_color_snapshot, pricing_breakdown_json, calculated_amount, printer_assigned, hold_reason, idempotency_key, created_at, updated_at)`
- `order_files`: `(id, order_id FK, shop_id FK, storage_key UNIQUE, original_filename, content_type, size_bytes, page_count, download_token_hash, download_expires_at, deleted_at, created_at)`

#### Local Agent SQLite Schema (`%LOCALAPPDATA%\AnkitRoyPrintAgent\local_history.db`, WAL mode)
- `print_history`: existing columns (`id`, `order_id`, `order_code`, `filename`, `local_filepath`, `copies`, `color_mode`, `custom_pages`, `total_pages`, `amount`, `status`, `payment_mode`, `files_json`, `date_str`, `time_str`, `created_at`) + `duplex_mode`, `paper_size`, `orientation`, `printer_name`, `hold_reason`, `server_synced INTEGER DEFAULT 1`
- `print_jobs_idempotency`: `(order_id TEXT PRIMARY KEY, state TEXT, attempts INTEGER DEFAULT 0, last_error TEXT, printed_at TEXT, server_synced INTEGER DEFAULT 0, updated_at TEXT)`

### 3.2.1 Job & Payment Status Lifecycle

```mermaid
stateDiagram-v2
    [*] --> PAYMENT_PENDING: Customer submits UPI / Counter order
    [*] --> QUEUED: Razorpay server-verified / Paid
    PAYMENT_PENDING --> QUEUED: Shopkeeper confirms Counter or UPI UTR
    PAYMENT_PENDING --> CANCELLED: Expired / Shopkeeper rejects
    QUEUED --> PRINTING: Agent acquires job + downloads & verifies all files
    QUEUED --> ON_HOLD: Printer offline / out of paper / jam
    ON_HOLD --> QUEUED: Printer ready + Shopkeeper/Agent resumes
    PRINTING --> COMPLETED: SumatraPDF exits 0 for all files
    PRINTING --> FAILED: Unrecoverable print error
    FAILED --> QUEUED: Shopkeeper triggers retry / reprint
    COMPLETED --> [*]: Server deletes customer file(s)
```

### 3.2.2 Customer Payment Options (UPI + Counter + Razorpay Online)
1. **UPI Direct / Dynamic QR (`UPI`):** Shopkeeper configures their shop `upi_id` (VPA, e.g. `shop@okaxis`) and `upi_display_name`. On checkout, the server computes `calculated_amount` and returns a signed `upi://pay?pa=<upi_id>&pn=<name>&am=<exact_amount>&tr=<order_code>&tn=AnkitRoyPrint-<order_code>&cu=INR` deep link + rendered QR code. Customer scans/pays via any UPI app (GPay/PhonePe/Paytm/BHIM) and submits the 12-digit UTR/reference (`PAYMENT_PENDING`), which the shopkeeper verifies in one click in the Shop Dashboard / Desktop Agent (`QUEUED` -> auto-prints!).
2. **Pay at Counter (`COUNTER`):** Customer submits order without online payment (`PAYMENT_PENDING`) and pays cash/counter UPI; shopkeeper approves in the queue to print.
3. **Razorpay Online (`RAZORPAY`):** Server creates Razorpay order for `calculated_amount * 100` paise using server-only `RAZORPAY_KEY_SECRET`, verifies HMAC-SHA256 signature & webhook server-side, and transitions directly to `QUEUED` -> auto-prints.

Key architectural invariants:
1. **Strict Tenant Isolation:** Every shopkeeper query and API route derives `shop_id` from the authenticated session/agent token—never trusting a client-supplied `shop_id` without ownership verification. Cross-tenant integration tests verify `403`/`404` on foreign `shop_id` access.
2. **Authoritative Server Pricing + Price Snapshot:**
   - Shopkeeper rates validated as numeric with `0 <= rate <= 1000` and max `2` decimal places.
   - Rate changes record an immutable `rate_audit_logs` row (`who`, `when`, `old`, `new`).
   - Order creation computes `amount = round(rate_snapshot * pages * copies + extras, 2)` on the server and stores `rate_*_snapshot` inside the `orders` row. Later rate updates never mutate existing orders, reports, or refunds.
3. **Server-Side Payment Verification:** Razorpay key secrets live strictly in server environment/vault—never in desktop `config.json` or client JS. Signature verification and Razorpay webhooks run server-side only.

### 3.3 Target Windows Print Agent Architecture (Modular Refactor)

Replace the monolithic `agent_gui.py` with a testable package `agent/` (packaged via PyInstaller + Windows installer as **Ankit Roy Print Agent**):

1. **`agent/paths.py` & Migration (`AzadPrintAgent` -> `AnkitRoyPrintAgent`)**
   - Primary data root: `%LOCALAPPDATA%\AnkitRoyPrintAgent\`
   - On first run, if `AnkitRoyPrintAgent` does not exist (or lacks `local_history.db` / `config.json`) and `%LOCALAPPDATA%\AzadPrintAgent\` exists, automatically copy `local_history.db`, `config.json` (re-encrypting secrets via DPAPI), and `daily_prints/` without data loss, while cleaning up the old `Azad Print Agent.lnk` shortcut and creating `Ankit Roy Print Agent.lnk`.
2. **`agent/security.py` (DPAPI + Safe Config)**
   - Encrypt sensitive values (`AGENT_TOKEN`, any local session credentials) using Windows `CryptProtectData` (`ctypes` -> `crypt32.dll`), storing non-secret preferences in JSON via thread-safe lock + atomic temp-file `os.replace()`.
   - Remove `RAZORPAY_KEY_SECRET` from local config and JS bridge entirely.
3. **`agent/local_db.py` (WAL SQLite + Idempotency)**
   - Persistent connection helper / context manager with `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;` and `try...finally` cleanup.
   - Schema extensions: `print_jobs_idempotency` (tracks `job_id`, `state`, `attempts`, `last_error`, `printed_at`, `server_synced`), plus `duplex`, `paper_size`, `orientation`, `printer_name` columns on `print_history`.
4. **`agent/ui_host.py` (Bundled Local UI + Restricted Bridge)**
   - Ship HTML/CSS/JS inside the agent bundle (`agent/ui/`), eliminating remote `/agent_ui.html` code execution inside the privileged bridge.
   - `AppBridge` validates all arguments, strips secrets from `get_init_data()`, moves network/print/QR operations off the UI thread (returning progress/results asynchronously), and constrains `open_order_file` / `reprint_order` to resolved paths inside `DAILY_PRINTS_DIR`.
   - Adds **System Tray** support (minimize to tray on close, status icon, quick pause/resume, exit) and **About / Licenses** view with SumatraPDF GPLv3 notice.
5. **`agent/printer.py` (Health Checks, Print Options, Routing)**
   - Pre-print Win32 spooler check (`WorkOffline`, `PrinterStatus`, `DetectedErrorState`): if offline/paper-out/jammed, hold jobs as `ON_HOLD` (with shopkeeper alert) instead of failing silently.
   - Extended SumatraPDF `-print-settings`: page ranges, `color`/`monochrome`, `<copies>x`, `duplex`/`duplexshort`/`duplexlong`/`simplex`, `paper=A4|A3|Letter`, `portrait`/`landscape`.
   - Multi-printer routing rules (e.g., B&W -> laser printer, Color -> inkjet/color printer, A3 -> wide printer).
6. **`agent/sync_client.py` (WebSocket + Adaptive Backoff + Signed Downloads)**
   - Primary real-time channel: WebSocket (`wss://.../ws/agent`) for instant job push; automatic fallback to polling with exponential backoff + jitter on disconnect/5xx (`502/503` Cold Start states distinct from `INVALID_TOKEN` / `DEVICE_LOCKED`).
   - Downloads via signed/expiring URLs with explicit `timeout`, `status_code == 200` check, `Content-Type` / `%PDF-` header verification, atomic write to `temp_downloads/`, then move to `daily_prints/` only after verification.
   - Strict all-files-downloaded barrier before transitioning job to `PRINTING`, and retryable `update-status` queue so server and local DB never diverge.
7. **`agent/qr_poster.py` (Offline QR Generation)**
   - Generate QR code locally in Python (e.g. `qrcode` / SVG embedded in HTML) so shop URLs never leak to `api.qrserver.com` and posters work offline.
   - Escape all shop names/IDs (`html.escape`) and brand footer as **Ankit Roy Print**.
8. **`agent/updater.py` (Phase 3)**
   - Check signed release manifest (`/api/agent/version`), verify SHA-256 + signature before invoking Windows installer update.

---

## 4. Target Security & Privacy Boundaries

- **Transport:** HTTPS / WSS only; `certifi` CA verification enabled.
- **Document Lifecycle:** Customer files stored with random UUID keys outside public web root; downloaded via short-lived signed URLs; auto-deleted on server immediately after `COMPLETED` confirmation (or hard TTL expiration) and purged locally after configurable retention (default 24h).
- **Auth & Rate Limiting:** Public `/api/register-shop` removed/admin-gated; login & first-login endpoints rate-limited; passwords hashed with `argon2` or `bcrypt`; agent tokens hashed at rest on server and DPAPI-encrypted on Windows.
- **GPLv3 Compliance:** `SumatraPDF.exe` license (`COPYING` / GPLv3 notice) bundled in app resources, visible in Desktop UI About dialog, and included in Windows installer license screen.
