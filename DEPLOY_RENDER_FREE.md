# Free 24x7 Deployment Guide — Render + Neon Postgres + UptimeRobot

Run **Ankit Roy Print Hub** 24x7 for **₹0 / $0 (no credit card required)** using Render's Free Web Service, Neon Serverless PostgreSQL, GitHub Releases, and UptimeRobot.

---

## Architecture Summary (Free Stack)

- **Backend & Frontend (`web/out/`)**: Hosted on **Render.com (Free Web Service)** with `--workers 1` (single in-memory WebSocket hub) and `--proxy-headers`.
- **Database (`DATABASE_URL`)**: **Neon.tech (Free Serverless PostgreSQL)** with `sslmode=require` and `psycopg_pool` connection pooling.
- **Upload Storage (`UPLOAD_DIR`)**: Ephemeral `/tmp/print_uploads` auto-cleaned immediately when printing completes/cancels and swept every 5 minutes past `FILE_TTL_MINUTES`.
- **38 MB Windows Agent Zip (`AGENT_DOWNLOAD_URL`)**: Served directly from **GitHub Releases** (302 redirect from `/downloads/Ankit_Roy_Print_Agent.zip` + direct UI link).
- **24x7 Keep-Alive**: **UptimeRobot (Free)** pings `GET /health` every 5 minutes so Render does not sleep after 15 minutes of inactivity.

---

## Step 1: Create Free PostgreSQL on Neon.tech

1. Sign up (no credit card needed) at <https://neon.tech> and create a new project (e.g., `ankit-roy-print`). Choose **AWS Singapore (`ap-southeast-1`)** for lowest latency in India.
2. In the Neon **Dashboard -> Connection Details**, select **Pooled connection** (or direct) and copy the `DATABASE_URL` string. It looks like:
   ```text
   postgresql://neondb_owner:PASSWORD@ep-xxxx-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require
   ```
3. Keep this URL handy — on startup, the server automatically creates all tables and indexes (`shops`, `users`, `orders`, `order_files`, `plans`, etc.) and seeds the `ADMIN` user.

---

## Step 2: Verify `Ankit_Roy_Print_Agent.zip` on GitHub Releases

`Ankit_Roy_Print_Agent.zip` (38 MB) is published on **GitHub Releases (`v2.0.0`)** and `render.yaml` already pre-populates `AGENT_DOWNLOAD_URL` and `AGENT_SHA256` pointing directly to:

```text
https://github.com/J0rd0n9386/ankit-roy-print-hub/releases/download/v2.0.0/Ankit_Roy_Print_Agent.zip
```

When updating the Windows agent in the future, upload a new release asset on GitHub **Releases** and update `AGENT_DOWNLOAD_URL`, `AGENT_RELEASE_VERSION`, and `AGENT_SHA256` in Render Environment variables so downloads never consume Render's free 100 GB/month egress bandwidth.

---

## Step 3: Deploy on Render.com (Free Plan)

1. Push your updated repository to GitHub.
2. Log in at <https://dashboard.render.com> (no credit card required).
3. Click **New +** -> **Blueprint**, select your `ankit-roy-print-hub` repo, and Render will automatically detect `render.yaml`:
   - **Plan**: `free`
   - **Build Command**: `pip install -r requirements-server.txt && ([ -f web/out/index.html ] || (cd web && npm ci && npm run build))`
   - **Start Command**: `uvicorn server.app:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips='*'`
   - **Health Check Path**: `/health`
4. Fill in the prompted **Environment Variables**:
   - `DATABASE_URL`: *(paste your Neon Postgres URL from Step 1)*
   - `ADMIN_EMAIL`: Your Super Admin daily login email (recommended, or use `ADMIN_MOBILE`)
   - `ADMIN_MOBILE`: *(Optional if `ADMIN_EMAIL` is set)* Super Admin fallback login mobile
   - `ADMIN_PASSWORD`: A strong unique password (do **not** use `ChangeMeAdmin!123`)
   - `ADMIN_NAME`: `Ankit Roy`
   - *(Optional initial free shop bootstrap on first DB startup)* `BOOTSTRAP_SHOP_NAME`, `BOOTSTRAP_SHOP_OWNER`, `BOOTSTRAP_SHOP_MOBILE`, `BOOTSTRAP_SHOP_PASSWORD`, `BOOTSTRAP_SHOP_FREE_DAYS` (`30`)
   - `AGENT_DOWNLOAD_URL`: Pre-populated to GitHub Release `v2.0.0`
   - `BASE_URL`: Wait until Render assigns your URL (e.g., `https://ankit-roy-print.onrender.com`), or leave blank initially (the server falls back automatically to Render's `RENDER_EXTERNAL_URL`), then set `BASE_URL` explicitly in **Environment** -> **Save Changes**.
   - *(Optional)* `PLATFORM_UPI_ID`: Your UPI ID for ₹50/mo cybercafe memberships.
5. Verify deployment:
   - Open `https://<your-app>.onrender.com/health` -> should return `{"status":"ok"}`.
   - Open `https://<your-app>.onrender.com/readyz` -> should return `{"status":"ready"}` (confirms Neon PostgreSQL connectivity).
   - Open `https://<your-app>.onrender.com/superadmin/` and log in with `ADMIN_EMAIL` (or `ADMIN_MOBILE`) and `ADMIN_PASSWORD` to view this week's auto-generated 1-month free code.

---

## Step 4: Set Up Free 24x7 Keep-Alive via UptimeRobot

1. Create a free account at <https://uptimerobot.com>.
2. Click **+ Add New Monitor**:
   - **Monitor Type**: `HTTP(s)`
   - **Friendly Name**: `Ankit Roy Print Hub`
   - **URL**: `https://<your-app>.onrender.com/health`
   - **Monitoring Interval**: `5 minutes`
3. Save the monitor. Because `/health` returns `200 OK` without touching the database, it keeps Render awake 24x7 while allowing Neon Postgres compute to remain efficiently idle when no shopkeepers or customers are active.

---

## Step 5: Connect the Windows Print Agent (`ARP_SERVER_URL`)

On each cybercafe's Windows PC:

- **Option A (In-App UI — easiest for shopkeepers):**
  1. Download and extract `Ankit_Roy_Print_Agent.zip` from your Shopkeeper Dashboard (`/dashboard/` -> **Connect printer**).
  2. Open **Shop Login**, enter your Render URL (`https://<your-app>.onrender.com`) in **Cloud Server URL**, and sign in with Mobile + Password or Shop ID + Agent Token.
  3. The agent automatically upgrades `https://` to `wss://.../ws/agent` for real-time push.

- **Option B (Environment Variable Override):**
  Run from PowerShell before starting the agent:
  ```powershell
  $env:ARP_SERVER_URL = "https://<your-app>.onrender.com"
  .\Ankit_Roy_Print_Agent.exe
  ```
  `ARP_SERVER_URL` always takes precedence on startup and connects securely over HTTPS and WSS.
