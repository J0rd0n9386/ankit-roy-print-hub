# Deployment, Backup & Operations Guide — Ankit Roy Print

## 1. Environment Variables
Copy `.env.example` to `.env` (never commit `.env`) and configure:
- `APP_ENV=production`
- `SECRET_KEY`: 32+ random characters (`python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `BASE_URL`: Public HTTPS origin (e.g. `https://print.ankitroy.in`)
- `ADMIN_MOBILE`, `ADMIN_PASSWORD`, `ADMIN_NAME`: Platform owner credentials (used only on initial DB bootstrap)
- `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`: Server-side only (use `rzp_test_*` in staging)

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
