# Implementation Walkthrough — Ankit Roy Print (Cloud Print SaaS)

> **Scope Completed:** Full multi-tenant **Ankit Roy Print** platform featuring a Next.js + `shadcn/ui` + MagicUI + Aceternity UI static frontend (`web/`), FastAPI + WebSocket backend (`server/`), and hardened Windows Print Agent (`agent/`), verified across unit/integration suites and live browser flows (`1280x800` and `375x812`).

---

## 1. Architecture & Before vs. After Behavior

| Area | Before (`Azad Print Agent.exe` v1.0.2) | After (**Ankit Roy Print** v2.0.0) |
|---|---|---|
| **Two User Interfaces** | Remote monolithic HTML page + public registration | **1. Customer (`/p/<shop-slug>` & `/`):** no login, PDF/image upload, live server quote, UPI QR/deep link/UTR + Razorpay + Counter, offline/expired blocking<br>**2. Shopkeeper (`/dashboard/`):** login with mobile + password, today's orders & B&W/Color pages, revenue, live queue, order history search & export, rates + audit log, live printer status, printable QR poster, plan expiry<br>*(Owner provisioning `/admin/` remains protected behind owner auth off main nav)* |
| **Print Gate** | Unpaid jobs risk early download | Strict server gate: `/api/agent/pending-jobs` and WebSocket `NEW_JOB` trigger only after `payment_status IN ('VERIFIED', 'PAID')` and `print_status = 'QUEUED'` |
| **Branding & Data Dir** | `"Azad Print"`, `%LOCALAPPDATA%\AzadPrintAgent\`, `Azad Print Agent.lnk` | `"Ankit Roy Print"`, `%LOCALAPPDATA%\AnkitRoyPrintAgent\` with automatic migration of history, config & printed files |
| **Secrets & Razorpay** | Plaintext `AGENT_TOKEN` & `RAZORPAY_KEY_SECRET` in `config.json` | `AGENT_TOKEN` encrypted via Windows DPAPI (`dpapi:...`); `RAZORPAY_KEY_SECRET` strictly server-side; zero secrets in JS bridge |
| **Print Features & Health** | Basic copies/color/pages; blind failure on printer errors | `duplex` (`none`/`long`/`short`), `paperSize` (`A4`/`A3`/`Legal`), `orientation`, B&W/Color/A3 routing, Win32 health check (`READY`/`PAPER_OUT`/`OFFLINE`/`ON_HOLD`) reported in heartbeat |
| **QR Poster & Packaging** | External `api.qrserver.com`, legacy QR URL | Offline `qrcode` generation encoding `/p/<shop-slug>` in both desktop agent and web dashboard (`GET /api/shop/qr-poster`); Inno Setup + `Ankit_Roy_Print_Agent.zip` |

---

## 2. Key Created & Updated Modules

- **Web Frontend (`web/`):** Next.js 16 (`output: "export"`), Tailwind v4, `shadcn/ui` (`base-nova`), MagicUI `@magicui/marquee`, Aceternity `@aceternity/spotlight`, bilingual Hindi/English toggle (`web/lib/i18n.ts`), [`web/app/p/page.tsx`](web/app/p/page.tsx), [`web/components/customer-flow.tsx`](web/components/customer-flow.tsx), [`web/app/dashboard/page.tsx`](web/app/dashboard/page.tsx), [`web/app/admin/page.tsx`](web/app/admin/page.tsx), [`web/app/setup-account/page.tsx`](web/app/setup-account/page.tsx).
- **Cloud Server (`server/`):** [`server/app.py`](server/app.py) (serves `web/out/`, `/p/{shop_slug}`, `.html` aliases, RSC payloads, CORS for local Next dev), [`server/db.py`](server/db.py) (`shop_slug`, printer telemetry columns, WAL SQLite), [`server/routes/public.py`](server/routes/public.py), [`server/routes/shop.py`](server/routes/shop.py) (`/api/shop/qr-poster`, reports, settings, tenant isolation), [`server/routes/agent.py`](server/routes/agent.py), [`server/routes/admin.py`](server/routes/admin.py).
- **Windows Agent (`agent/`):** [`agent/sync_client.py`](agent/sync_client.py), [`agent/qr_poster.py`](agent/qr_poster.py), [`agent/ui_host.py`](agent/ui_host.py), [`agent/printer.py`](agent/printer.py), [`agent/security.py`](agent/security.py), [`agent/migrate.py`](agent/migrate.py).

---

## 3. Verification Results

- **Frontend Lint, Typecheck & Build (`web/`):**
  - `npm run lint`: `0` errors (`1` non-blocking Next warning in `customer-flow.tsx`)
  - `npm run typecheck` (`tsc --noEmit`): passed (`0` errors)
  - `npm run build`: compiled in `2.1s`, static export routes `/`, `/p`, `/dashboard`, `/admin`, `/setup-account` generated cleanly into `web/out/`
- **Backend Lint (`ruff check agent server tests scripts`):** `All checks passed!` (`0` errors)
- **Automated Tests (`pytest -v`):** `26 passed in 15.68s` covering DPAPI, `AzadPrintAgent` migration, SQLite WAL idempotency, SumatraPDF CLI flags + printer health check, sync backoff/retry/`ON_HOLD`/file validation, Ed25519 + SHA-256 updater, hardened `AppBridge`, invite-only onboarding, strict cross-tenant isolation, decimal rate validation & snapshot immutability, payment-before-print gating (`pending-jobs` & WebSocket `NEW_JOB` after `/confirm-payment`), printer telemetry & `/api/shop/qr-poster`, Razorpay HMAC/webhook verification, Excel/CSV/PDF exports, SQLite backup, and `/p/<shop-slug>` HTTP 200 routing.
- **Live Localhost Browser Verification (`http://127.0.0.1:8000`):**
  - **1280x800 Desktop:** Verified 2-interface top navbar (`Print / Upload` & `Shop Dashboard`), Hindi/English toggle, direct `/p/ankit-roy-demo-print-hub` upload of `sample_print.pdf` (`3p` -> `₹7.50`), live custom page range reprice (`1-2` × `2` copies -> `₹10.00`), UPI QR + `upi://pay` link + UTR submission (`ARP-0423E7`), offline/invalid `/p/nonexistent-shop` blocking state, and Shopkeeper `/dashboard/` (Printer Status, Plan Expiry, Today's Orders & B&W/Color KPIs, `Verify Payment`, History search & `.xlsx`/`.pdf`/`.csv` export, Rates + Audit Log, and Printable `/p/<shop-slug>` QR Poster).
  - **375x812 Mobile:** Verified `html`/`body`/`header`/`main`/`footer` fit `360px <= 375px` with `0` horizontal page overflow on both `/p/ankit-roy-demo-print-hub` and `/dashboard/` (`TabsList` wrapping cleanly into 3 rows at `328px`, queue table horizontally scrollable inside `tableContainer` at `296px`), with `0` console errors.

### Browser Screenshots

**Desktop Customer Direct QR Upload (`/p/ankit-roy-demo-print-hub`, 1280x800):**
![Desktop Customer Direct QR Upload](docs/screenshots/desktop_customer_p_slug_1280.png)

**Desktop Shopkeeper Dashboard (1280x800):**
![Desktop Shop Dashboard](docs/screenshots/desktop_dashboard_1280.png)

**Desktop Shopkeeper Printable QR Poster Tab (1280x800):**
![Desktop QR Poster](docs/screenshots/desktop_qr_poster_1280.png)

**Mobile Customer Direct QR Upload (375x812):**
![Mobile Customer Direct QR Upload](docs/screenshots/mobile_customer_p_slug_375.png)

**Mobile Shopkeeper Dashboard Queue (375x812):**
![Mobile Shop Dashboard](docs/screenshots/mobile_dashboard_375.png)

**Mobile Shopkeeper QR Poster Tab (375x812):**
![Mobile Shop QR Poster](docs/screenshots/mobile_qr_poster_375.png)
