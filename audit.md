# Security, Stability & Product Audit (`Azad Print Agent` -> `Ankit Roy Print`)

> **Scope:** Phase 0 static audit of the shipped executable `C:\Users\ANKIT\Downloads\Azad_Print_Agent\Azad_Print_Agent\Azad Print Agent.exe` (never executed) reconciled against the **Ankit Roy Print** Project Brief.
>
> **Artifact Fingerprints:**
> - File size: `26,170,663` bytes
> - SHA-256: `72b266060a9b570308818e3513e2c51a051f10471d615e2a6daca4d0f9da9201`
> - Packaging: PyInstaller (`pyvers=314`, `python314.DLL`, `68` CArchive TOC entries, `594` PYZ modules)
> - Entry script: `agent_gui.py` (`APP_VERSION = "1.0.2"`, `SERVER_URL = "https://cloud-print-systrm.onrender.com"`, lines `1–1054` inspected via Python 3.14 bytecode disassembly)
> - Bundled external binary: `SumatraPDF.exe` (`20,292,984` bytes uncompressed)
> - Server code & live database: **Not present in workspace** (`[TODO-OWNER]`)

---

## 1. Evidence Classification

- **Observed:** Facts directly read from the PyInstaller archive, TOC, and `agent_gui.py` bytecode/constants.
- **Inferred:** Server-side behavior implied by client requests and response field lookups (`[INFERRED]`).
- **Unknown:** Backend stack, database, storage, deployment setup, and undecided monetization/payment routing (`[TODO-OWNER]`).

---

## 2. Critical & High-Severity Findings

### H1. Plaintext Secrets Stored Locally & Exposed Across JS Bridge (Observed)
- **Where:** `agent_gui.py` (`load_config` L261, `save_config_file` L277, `AppBridge.get_init_data` L638, `register_new_shop` L674, `login_mobile_password` L707, `save_settings_full` L771).
- **What happens:**
  - `config.json` in `%LOCALAPPDATA%\AzadPrintAgent\` stores `AGENT_TOKEN`, `RAZORPAY_KEY_ID`, and `RAZORPAY_KEY_SECRET` in unencrypted JSON.
  - `AppBridge.get_init_data()` passes the entire `config` dictionary (including `rzpSecret` and `agentToken`) into the WebView JavaScript context.
  - `register_new_shop()` and `save_settings_full()` send `rzpSecret` through the desktop client; `login_mobile_password()` reads `razorpay_key_secret` from the server login response and persists it locally.
- **Risk:** Any local file read, backup copy, or XSS/UI compromise steals `RAZORPAY_KEY_SECRET` and `AGENT_TOKEN`.
- **Remediation (Phase 1):** Never return or persist `RAZORPAY_KEY_SECRET` on the client; keep Razorpay secrets strictly server-side. Encrypt `AGENT_TOKEN` and sensitive local credentials at rest using Windows DPAPI (`CryptProtectData` / `CryptUnprotectData`), and redact secrets from `get_init_data()`.

### H2. Remote HTML Executed Inside a Privileged Desktop WebView Bridge (Observed)
- **Where:** `load_smart_ui()` L359, `<module>` L1043–1054 (`webview.create_window(..., html=live_ui_html, js_api=bridge)`).
- **What happens:**
  - On startup, the agent downloads `/agent_ui.html` over HTTP (caching to `ui_cache.html`) and renders it inside WebView2 with `AppBridge` attached.
  - `AppBridge` exposes `os.startfile(...)` (`open_order_file` L971), `subprocess.run(...)` (`reprint_order` L934, `print_pdf` L331, `generate_and_download_qr_pdf` L800), SQLite mutations (`update_order_status` L997), and credential changes (`save_settings_full` L771).
- **Risk:** Compromising `/agent_ui.html` (server breach, supply-chain issue, or local cache tampering of `ui_cache.html`) grants arbitrary printing, local file opening via `os.startfile`, and credential exfiltration on every connected shop PC.
- **Remediation (Phase 1 & 3):** Bundle signed/versioned UI assets directly inside the desktop agent instead of executing remote HTML with full Python bridge access; enforce strict input validation and allowlisted file paths on every `AppBridge` method (especially `open_order_file` and `reprint_order`).

### H3. Unauthenticated & Unvalidated Document Downloads (`/uploads/<file>`) (Observed)
- **Where:** `AgentWorker._single_pass()` L538–550.
- **What happens:**
  - Download URL is constructed directly as `f"{SERVER_URL}/uploads/{current_fname}"` without URL encoding (`urllib.parse.quote`) and without auth headers (`x-agent-token` / signed URL token).
  - `requests.get(file_url, timeout=30)` does **not** check `f_res.status_code == 200` or `Content-Type` / `%PDF-` magic bytes before writing `f_res.content` to disk and passing it to SumatraPDF.
  - Filename sanitization (`c.isalnum() or c in ('.', '_', '-')`) still permits `..` sequences (e.g., `..pdf`), though the prefix `{display_id}_{f_idx}_` currently mitigates path traversal outside `DAILY_PRINTS_DIR`.
- **Risk:**
  - Server-side `/uploads/` may allow unauthenticated access to customer documents (`[INFERRED]` — must verify on server).
  - If `/uploads/<file>` returns a `404`/`500`/`502` HTML page, the agent saves HTML as a `.pdf` and sends it to the printer.
  - Customer files remain on disk locally for 24 hours (`86400` seconds in `cleanup_old_files` L63) and server-side retention is unknown (`[TODO-OWNER]`).
- **Remediation (Phase 1):** Use short-lived signed/authenticated download URLs, verify HTTP `200`, validate content type / PDF header (`%PDF-`) and file size, sanitize filenames via `Path(name).name` + UUIDs, and configure explicit post-print retention/deletion policies both locally and on the server.

### H4. Public Shop Self-Registration Conflicts with Invite-Only Governance (Observed vs. Brief)
- **Where:** `AppBridge.register_new_shop()` L674 (`POST /api/register-shop`).
- **What happens:** The shipped agent exposes a public self-registration path (`/api/register-shop`).
- **Risk:** Violates Section 1.1 Rule 1 (*Invite-only onboarding*: only the platform owner Ankit Roy may add cybercafes).
- **Remediation (Phase 1 / 5):** Remove public self-registration from the agent UI; disable or admin-protect `/api/register-shop` on the server; move to admin-provisioned shop creation with first-login password setup links.

### H5. Client-Side / Integer-Only Rates vs. Authoritative Server Pricing (Observed vs. Brief)
- **Where:** `register_new_shop` L680 (`int(rate_bw)`), `save_settings_full` L779 (`int(rate_bw)`), `AgentWorker._single_pass` L443 (`rateBw`/`rateColor`).
- **What happens:**
  - `int()` rejects valid decimal rates (e.g. `1.50`, `2.50` INR/page), whereas Section 1.1 Rule 5 specifies `0` to `1000` with max `2` decimals.
  - Server-side price calculation, price snapshots inside orders, rate-change audit logging, and strict `shop_id` tenant isolation cannot be verified until the server codebase is audited (`[TODO-OWNER]`).
- **Remediation (Phase 1 / 4):** Switch agent UI & bridge validation to `Decimal` / `round(..., 2)` within `[0, 1000]`; enforce server-authoritative pricing, immutable per-order price snapshots, rate audit logs, and tenant isolation tests on the backend.

### H6. Agent Token & Machine-ID Licensing Weaknesses (Observed)
- **Where:** `get_hardware_machine_id()` L249, `AgentWorker._single_pass()` L409, L418–428, L477–481, `AppBridge.login_token_shopid()` L739.
- **What happens:**
  - `machineId` is computed purely client-side from `(Get-CimInstance Win32_ComputerSystemProduct).UUID` (truncated to `PC-<12 chars>`) and falls back to the static string `"PC-MAIN-NODE"` whenever PowerShell/WMI fails or returns fewer than 6 chars—causing unrelated shops to collide on `"PC-MAIN-NODE"` or spoof any `x-machine-id` HTTP header trivially.
  - Conversely, legitimate shopkeepers who reinstall Windows, replace a motherboard, or switch PCs hit `403 DEVICE_LOCKED` with no self-service or admin machine-unbind flow.
  - `AGENT_TOKEN` is force-uppercased (`.strip().upper()`) across `_single_pass`, `login_token_shopid`, `save_settings_full`, renewal calls, and `update-status`, reducing token keyspace and breaking high-entropy mixed-case/JWT tokens.
  - `GET /api/agent/pending-jobs` sends `token` in **URL query parameters** (`params={'shopId': ..., 'token': ..., 'machineId': ...}`), leaking bearer credentials into proxy/Render access logs.
- **Risk:** Token leakage via HTTP logs, trivial header spoofing, and accidental lockouts on `"PC-MAIN-NODE"` or hardware upgrades.
- **Remediation (Phase 1 / 5):** Use high-entropy random tokens stored hashed on the server (`SHA-256`/HMAC) and DPAPI-encrypted locally without `.upper()`; pass auth strictly in `Authorization: Bearer` / `x-agent-token` headers (never query strings); derive machine fingerprint from a multi-factor Windows MachineGuid + persistent DPAPI-protected agent installation UUID; add admin "Reset / Rebind Machine" action.

---

## 3. Medium-Severity Reliability, Concurrency & Functional Bugs

### M1. Duplicate-Print & Split-State Risk on Status Update Failure (Observed)
- **Where:** `AgentWorker._single_pass()` L491–494, L582–617.
- **What happens:**
  - `POST /api/agent/update-status` (`PRINTING` and `COMPLETED`/`FAILED`) has **no `timeout` argument** and never checks `response.status_code`.
  - A hung server freezes `sync_lock` forever; a failed `COMPLETED` post leaves the server order in `PRINTING` while `add_local_history()` already saved the row locally. Reinstalling or wiping `local_history.db` can cause duplicate prints unless the server enforces idempotent state transitions.
  - `self.processing_orders.add(order_id)` is never removed on transient errors, blocking automatic retries for the lifetime of the agent process.

### M2. Partial Batch Failure Still Prints & Marks Entire Job `FAILED` (Observed)
- **Where:** `AgentWorker._single_pass()` L534–595.
- **What happens:**
  - If file 1 of a 2-file order fails to download (`dl_success = False`), the loop still downloads and prints file 2, then computes `all_success = dl_success` -> `FAILED`, causing a half-printed order marked failed.
  - Conversely, if `downloaded_paths` is empty while `dl_success` remains `True`, the order would be marked `COMPLETED` without printing anything.

### M3. Render Cold Starts & Non-Auth Errors Misclassified as `DISCONNECTED` (Observed)
- **Where:** `load_smart_ui()` L361 (`timeout=3`), `AgentWorker._single_pass()` L428 (`timeout=5`), L469–470.
- **What happens:**
  - Any HTTP status other than `200`, `401`, or `403` (including `500`, `502`, `503` during Render free-tier cold starts) sets `status = 'DISCONNECTED'` (`"Shop not found on server"`), misleading the shopkeeper.
  - No exponential backoff or retry queue exists; the worker strictly sleeps `3` seconds (`AgentWorker._loop` L630) and hammers `/api/agent/heartbeat` + `/api/agent/pending-jobs` every 3 seconds.

### M4. Token Normalization & Unsynchronized Shared State (Observed)
- **Where:** `AgentWorker._single_pass()` L409, `AppBridge.login_token_shopid` L739, `save_config_file` L277, SQLite helpers L76–248.
- **What happens:**
  - `AGENT_TOKEN` is forced to `.strip().upper()` in `_single_pass`, `login_token_shopid`, `save_settings_full`, `create_renew_order`, `verify_renew_payment`, and `update_order_status` — breaking case-sensitive/JWT/cryptographic tokens if the backend uses them.
  - Global `config` dict is mutated concurrently by `AgentWorker` and `AppBridge` without a lock, and `save_config_file` uses non-atomic `open(..., 'w')` (crash mid-write corrupts `config.json`).
  - SQLite opens fresh connections per call without `PRAGMA journal_mode=WAL`, `busy_timeout`, or guaranteed `finally: conn.close()`, risking `database is locked` errors under concurrent UI + worker reads/writes.
  - `get_recent_orders` (L210–225) uses `GROUP BY order_id` with non-aggregated columns (`id`, `order_code`, etc.), which has implementation-defined row selection in SQLite, and reconstructs `timestamp` by parsing `date_str + ' ' + time_str`.

### M5. UI Thread Blocking, HTML/PowerShell Injection & External QR API (Observed)
- **Where:** `create_desktop_shortcut()` L290, `generate_and_download_qr_pdf()` L800, `AppBridge` methods.
- **What happens:**
  - `create_desktop_shortcut` interpolates paths directly into a PowerShell command string on every startup (breaks/injectable if profile paths contain quotes or `$`).
  - `generate_and_download_qr_pdf` sends the shop URL to third-party `https://api.qrserver.com/v1/create-qr-code/` and interpolates unescaped `shop_name` and `shop_id` into HTML (`qr_poster.html`).
  - Synchronous `requests` and `subprocess` calls inside `AppBridge` methods block the pywebview UI thread.
  - `get_installed_printers()` (L328) omits `"Windows Default Printer"` whenever any named printer exists, making it harder to switch back if selected.
  - `TEMP_DIR` (`temp_downloads/`) is created and cleaned by `cleanup_old_files()`, yet `_single_pass()` writes directly into `DAILY_PRINTS_DIR` (`daily_prints/`), leaving `temp_downloads/` unused.

### M6. Missing Printer Health Checks, Print Options, Installer, Auto-Update & CI (Observed)
- **Where:** `print_pdf()` L331, `get_installed_printers()` L323, packaging.
- **What happens:**
  - `print_pdf()` only supports `custom_pages`, `color`/`monochrome`, and `<copies>x` via SumatraPDF `-print-settings`. No duplex (`duplex`/`duplexshort`/`duplexlong`), paper size (`paper=A4`, etc.), orientation, or multi-printer routing (e.g. color printer vs. B&W laser printer).
  - No `Win32_Printer` status pre-check (`PrinterStatus`, `WorkOffline`, `DetectedErrorState`) before dispatching jobs.
  - No system tray mode (closing the window terminates the print worker), no Windows installer, no signed auto-updater, and no automated tests or CI.

---

## 4. Branding & Data Migration Audit (Observed)

Every legacy `"Azad Print"` reference recovered from `Azad Print Agent.exe`:

| Location in `agent_gui.py` / Artifact | Current Value | Required Target Value (**Ankit Roy Print**) |
|---|---|---|
| Shipped ZIP / Exe name | `Azad_Print_Agent` / `Azad Print Agent.exe` | `Ankit_Roy_Print_Agent` / `Ankit Roy Print Agent.exe` |
| Data directory (`DATA_DIR`) | `%LOCALAPPDATA%\AzadPrintAgent` | `%LOCALAPPDATA%\AnkitRoyPrintAgent` (**with auto-migration from `AzadPrintAgent`**) |
| Desktop shortcut (`create_desktop_shortcut`) | `Azad Print Agent.lnk` / `"Azad Print Desktop Client Agent"` | `Ankit Roy Print Agent.lnk` / `"Ankit Roy Print Desktop Client Agent"` (and remove legacy shortcut safely) |
| Window title (`webview.create_window`) | `"Azad Print Agent - Desktop Client"` | `"Ankit Roy Print Agent - Desktop Client"` |
| Offline fallback HTML (`load_smart_ui`) | `"Azad Print Agent Initializing..."` | `"Ankit Roy Print Agent Initializing..."` |
| QR poster fallback name & footer | `"Azad Print Shop"` / `"Powered by Azad Print SaaS Platform"` | `"Ankit Roy Print Shop"` / `"Powered by Ankit Roy Print"` |

---

## 5. Legal & Compliance Audit

- **SumatraPDF License (GPLv3):** `SumatraPDF.exe` (`20,292,984` bytes) is bundled inside the PyInstaller package and executed via CLI. Under GPLv3 (and standard aggregation/CLI invocation considerations), the repository, desktop UI ("About / Licenses"), and Windows installer **must** preserve the SumatraPDF copyright & GPLv3 license notice and clearly document compliance before commercial distribution.

---

## 6. Open Audit Gaps (`[TODO-OWNER]`)

The following cannot be verified from `Azad Print Agent.exe` alone and require owner input or backend repo access before Phase 1 backend work:
1. Cloud server repository, runtime stack, database engine, file storage location, and Render plan (`https://cloud-print-systrm.onrender.com`).
2. Whether `/uploads/<file>` is currently publicly accessible without auth and whether uploaded customer files are auto-deleted on the server.
3. Exact server-side handling of `/api/register-shop`, `/api/shop/login`, `/api/agent/*`, Razorpay webhooks, and customer payment routing.
