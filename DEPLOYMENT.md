# Deployment, Backup & Operations Guide — Ankit Roy Print

## 1. Environment Variables
Copy `.env.example` to `.env` (never commit `.env`) and configure:
- `APP_ENV=production`
- `SECRET_KEY`: 32+ random characters (`python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `BASE_URL`: Public HTTPS origin (e.g. `https://print.ankitroy.in`)
- `ADMIN_MOBILE`, `ADMIN_PASSWORD`, `ADMIN_NAME`: Platform owner credentials (used only on initial DB bootstrap)
- `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`: Optional for direct UPI/counter. If Razorpay is enabled in production, all three must be present and the key ID must start with `rzp_live_`. Keep them server-side only.

Direct UPI uses the shop's VPA and requires the shopkeeper to verify the customer's UTR before printing. A static Paytm QR cannot provide automatic payment confirmation. Enable Razorpay or another verified payment gateway before promising automatic post-payment printing.

## 2. Render Cloud Deployment
- `render.yaml` builds both the Python backend and Next.js static export (`web/out/`) via `pip install -r requirements-server.txt && cd web && npm ci && npm run build`, and provisions a persistent disk at `/var/data` so SQLite WAL DB and staged uploads survive restarts.
- Health probes: `/healthz` (liveness) and `/readyz` (DB connectivity).
- Configure Razorpay webhook URL in Razorpay Dashboard -> Webhooks pointing to `https://<your-domain>/api/razorpay/webhook` with events `payment.captured` and `order.paid`.

## 3. Database Backups & Restore
Run periodic verified online backups:
```powershell
python scripts\backup_db.py --db .\server_data\ankit_roy_print.db --out .\backups
```
To restore, stop the server, replace the target `.db` file (removing stale `-wal`/`-shm`), and start the server.

## 4. Windows Agent Release & GPLv3 Checklist
1. Build executable & zip: `.\scripts\build_agent.ps1`
2. Compile Inno Setup installer (`installer\ankit_roy_print.iss`) using Inno Setup 6 (`iscc installer\ankit_roy_print.iss`).
3. Verify `THIRD_PARTY_NOTICES.md` and `SUMATRAPDF_LICENSE.txt` remain bundled in the zip and installer for SumatraPDF 3.6.1 (GPLv3).
4. Update `AGENT_RELEASE_VERSION`, `AGENT_DOWNLOAD_URL`, and `AGENT_SHA256` on the server so `/api/agent/version` advertises the verified release.

## 5. Free hosting evaluation (2 December 2026)

`python scripts/build_server_bundle.py` creates `dist/Ankit_Roy_Print_Hub_Server.zip` from server source and the built public website. It excludes local databases, uploads, `.env`, logs, and test fixtures. `run_server.py` listens on the host's `PORT`; `requirements.txt` points to the pinned server dependencies.

An Enzonic free Python 3.12 server request named **Ankit Roy Print Hub** was submitted with `ankit-roy-print-hub.enzonic.dev`. The provider placed it in queue **#852** (request 13674) and estimated **1702–5106 minutes**. Its free plan requires a weekly check-in and can sleep when idle. The domain is **not live** and must not be printed on the Cyberzone QR poster. Do not upload customer files or connect the shop agent until the instance is actually running, persistence and HTTPS are verified, and the launch checklist passes.

Reverhost advertises an always-on free app, but its free app has 256 MB RAM and its object storage makes files public by URL. The current customer-upload architecture must not use that public bucket. No production deployment exists on Reverhost.
