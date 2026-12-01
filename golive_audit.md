# Ankit Roy Print Hub go-live audit — Cyberzone shop — 1 December 2026

## Scope and decision

Read-only inspection of this checkout, its local SQLite database, and the supplied `dist/Ankit_Roy_Print_Platform.zip` (194 entries). **Ankit Roy Print Hub is the product/project name; Cyberzone is the first shop.** Text inside the ZIP was treated as project evidence, not as an instruction overriding the user's approval boundary. The ZIP has source, tests, docs and `.env.example`, but no `server_data`, `.env`, uploaded customer files or backups. The deployed Render `/var/data` database, object storage, Razorpay dashboard, DNS, and the actual shop PC were **not** accessible here; their counts and configuration must be checked before any deletion. No cleanup has run. Do not assume this local database is production.

**Cyberzone is absent from the local database.** `shops` has one row: ID 1, code `ARP-1001`, slug `ankit-roy-demo-print-hub`, name `Ankit Roy Demo Print Hub`, status `ACTIVE`. There is no Cyberzone row to preserve here. Before launch, create/verify Cyberzone in the actual production database, with its real slug, rates, UPI details, shopkeeper account, agent binding, and printer settings. Preserve the platform ADMIN user ID 1, the four `plans` rows, and all schema/migrations. Do not relabel shop 1 as Cyberzone without separately verifying the intended identity and payment ownership.

## Local data inventory and proposed criteria

| Location | Count / IDs | Evidence and disposition |
| --- | --- | --- |
| `server_data/ankit_roy_print.db` `shops` | 1; ID 1 | Name and slug explicitly contain `Demo`. Candidate for deletion **only after** confirming this is not a real shop and that no later real orders have attached. |
| `users` | 2; ID 1 ADMIN, ID 2 SHOPKEEPER/shop 1 | User 2 belongs to the explicit demo shop; candidate. ADMIN ID 1 must be kept and its credentials rotated/verified. Names alone are not criteria. |
| `orders` | 4; IDs 1–4, all shop 1 | ID 1 code `ARP-DEMO01` explicitly demo. IDs 2–4 have ordinary codes and `VERIFIED` payments; shop ownership alone does **not** prove they are fake. Require operator/payment reconciliation and explicit approval for each ID. ID 1 amount ₹16, IDs 2–4 ₹15, ₹15, ₹10. Three are `QUEUED`; stop the agent before any approved cleanup. |
| `order_files` | 3; IDs 1–3 | IDs 1/2/3 belong to orders 2/3/4. ID 1 is already marked deleted; IDs 2 and 3 point to present PDFs. Candidate only if parent orders 2–4 are individually approved as test. |
| `notification_logs` | 3; IDs 1–3 | Linked respectively to orders 2–4. Same approval criterion as parent orders. |
| `shop_invites`, `rate_audit_logs`, `subscription_payments` | 0 each | No rows to remove locally. |
| `plans` | 4 | Product reference data seeded by `server/db.py`; keep. |
| `server_data/uploads/shop_1/` | 2 PDFs, 981 bytes each | UUID paths `4499dea143bc4845a24f8d72c3947154.pdf` and `071920ba6e524200a25eeea5258d5654.pdf`, matching `order_files` IDs 2/3. Delete only with approved parent order IDs and after backup. Do not wipe the upload directory. |
| `backups/` | Absent | No local backup found. This does not establish deployed backup status. |

The server database is 106,496 bytes. No age threshold is a demo criterion. The current repository also has `.ruff_cache` (14 files), `web/.next` (335), `web/out` (64), `build` (14), `dist` (6); these are generated development/build artifacts, not customer records. `.pytest_cache` was inaccessible to recursive inspection. No deletion of these is proposed for go-live.

## Code and configuration findings

- `server/db.py` seeds the four real plan definitions and an ADMIN only when none exists. `server/config.py` has development fallback credentials and a development `SECRET_KEY`; `.env.example` documents example credentials and localhost. No `.env` file was present in this checkout. Production must require supplied env vars and rotate any credentials derived from examples; never print their values.
- `tests/conftest.py` creates temp test databases, fake Razorpay test keys, and test users under pytest temporary paths. `tests/server/helpers.py` has test-only login defaults. These are fixtures, not live rows. No dedicated test API endpoint was found; `/api/register-shop` in `server/routes/auth.py` needs review as a potentially public onboarding path.
- `server/app.py` hardcodes CORS origins to localhost/127.0.0.1 on port 3000. `server/config.py` defaults `BASE_URL` to local HTTP. `web/lib/api.ts` contains a local API fallback. `agent/__init__.py` defaults to `https://cloud-print-systrm.onrender.com`; verify that it is the intended production origin before distributing the agent or QR poster. `render.yaml` specifies a paid `starter` service, a persistent disk, and env var names, but does not prove deployed settings.
- Razorpay settings are read from `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET`; local env values were not inspected or printed. `tests/conftest.py` has explicit fake `rzp_test` values. `DEPLOYMENT.md` describes `/api/razorpay/webhook`; actual dashboard URL and live key mode require separate verification. Notification webhook is optional via `NOTIFICATION_WEBHOOK_URL`.
- Auth has an in-memory limiter (`server/routes/auth.py`, 25/minute). Public quote, upload/order, status and Razorpay verification routes need production rate-limit review. `server/services/files.py` allows PDF/JPG/PNG and caps raw upload at 25 MB. Completed/cancelled order files are deleted through `delete_order_files`; a five-minute periodic TTL reaper is configured in `server/app.py`. Confirm the shop-off guard and file retention in live tests.
- Agent runtime paths are `%LOCALAPPDATA%/AnkitRoyPrintAgent/` (`agent/paths.py`): `local_history.db`, `temp_downloads/`, `daily_prints/`, `config.json`, `logs/`, `.device_id`, and generated `qr_poster.html`; a legacy `%LOCALAPPDATA%/AzadPrintAgent/` may migrate. The shop PC was not accessible here, so counts are unknown. Preserve printer configuration and device identity unless the exact reset inventory is approved. `ui_cache.html` is mentioned in the reset request but not found in the current path definitions; check the actual PC.

## Approval-gated execution plan

1. **Freeze and identify.** Inspect the deployed database read-only, reconcile payment IDs and all order IDs with Razorpay/shop records, identify Cyberzone and its slug, and record an exact allowlist. Stop new test traffic and the demo agent. Never include orders created after the snapshot.
2. **Backup.** On the deployment host, use `python scripts/backup_db.py --db /var/data/ankit_roy_print.db --out /var/data/backups` (SQLite online backup handles WAL). Archive `/var/data/uploads` with `tar -czf <dated-private-path>/uploads.tar.gz -C /var/data uploads`. Store a second encrypted/off-host copy. Verify `PRAGMA integrity_check`, table counts/IDs in the dump, archive listing, SHA-256 checksums, and a restore rehearsal in an isolated directory. Ensure backup storage is not served publicly.
3. **Dry-run.** A read-only script must print source DB identity, snapshot timestamp, explicit candidate IDs per table, counts, payment statuses, linked upload paths, and a digest of the allowlist. It must abort if Cyberzone matches a candidate or any ID differs from the approved snapshot. IDs 2–4 and their dependents stay out until payment reconciliation proves they are test transactions.
4. **Delete script after separate “go”.** In one SQLite `BEGIN IMMEDIATE` transaction, recheck exact IDs, shop codes/slugs, row counts, payment state, and snapshot cutoff; delete approved dependent rows before parent orders/shop. Roll back on any mismatch. SQLite cannot transactionally remove PDFs: move only approved file paths to a private quarantine after DB commit, verify, then purge after retention. Preserve the backup and manifest. Never use a broad `DELETE WHERE shop_id=1` without ID allowlists and rechecks.
5. **Production switch.** Set `APP_ENV=production`, a strong env-only `SECRET_KEY`, live `rzp_live` key ID/secret and live webhook secret, public HTTPS `BASE_URL` and agent `SERVER_URL`, exact CORS origin, debug off, and production admin credentials. Check webhook URL/events and signature, disable any test/onboarding routes not required, and ensure no secret in repository, poster, logs, or frontend. Rotate any default credentials that reached deployment.
6. **Shop PC reset and QR.** Inventory actual agent files first. After approval, back up and clear only approved `local_history.db`, `temp_downloads/`, `daily_prints/`, and `ui_cache.html` if present; retain `config.json` and `.device_id` unless separately approved. Log in afresh as Cyberzone, verify shop code/slug and printer, then regenerate poster using `https://<production-origin>/p/<verified-cyberzone-slug>` and scan it on a phone.
7. **Verification.** Cyberzone login and agent binding work; dashboard starts at zero orders/revenue only if Cyberzone is a new clean shop; customer page and quote load; no approved demo PDFs remain; agent reports “Online and ready.” Check production DB and shop PC, not just this checkout.

## Launch safety checklist

- [ ] HTTPS and valid certificate on customer, API, WebSocket and webhook origins.
- [ ] Exact production CORS origins; no unnecessary localhost origins.
- [ ] Rate limits on public quote, order/upload, status and payment endpoints; auth limiter suitable across instances.
- [ ] File type/content validation and 25 MB cap tested through proxy; overall request and page-count/resource limits checked.
- [ ] Customer files deleted after completed/cancelled print and TTL; retention and orphan cleanup verified.
- [ ] Disabled/offline/expired shop blocks new customer orders and does not silently accept payment.
- [ ] Error monitoring, alert destination, and secret-safe logs configured.
- [ ] Daily verified database backup plus uploads archive, off-host copy, restore drill and retention.
- [ ] Paid always-on host, persistent disk, health monitoring; no free-tier cold starts or sleep.
- [ ] Cyberzone rates, UPI/Razorpay recipient, printer mapping, live webhook and refund permissions confirmed.

**Approval boundary:** this document proposes candidate records; it does not authorize deletion. Obtain approval of an exact deployed ID/file manifest, then run backup and dry-run, show their output, and wait for the separate “go” before deletion.

## Local backup and rehearsal results

On 1 December the local SQLite backup and the uploads archive were written under `backups/20261201T111642Z/`. The database passed integrity and foreign-key checks. The archive passed its CRC check and both file contents matched the source by SHA-256. This is a local backup only. The read-only run of `python scripts/golive_cleanup.py` listed only order 1, zero dependent rows and zero physical files. The apply option is scoped to this checkout and compares its database contents to this specific backup under a write lock. A changed database requires a fresh review. The previous broad candidate list is an inventory, not the apply list.

Source review confirmed that public self-registration returns HTTP 403. Disabled and expired shops are rejected, but the public active-shop check does not verify a recent agent heartbeat. The Razorpay webhook and browser verification handlers can also set an already completed order back to QUEUED on repeat delivery. Check and resolve both conditions before accepting live payments.
The working checkout now requires a heartbeat within 120 seconds before creating a production order. Browser confirmation and webhook handling now queue only PAYMENT_PENDING customer orders. These changes require deployment. The supplied ZIP predates them.
Local cleanup completed after the post-preview instruction to proceed. Exactly orders.id=1 was removed. A fresh connection confirmed IDs 2, 3 and 4 remain and foreign_key_check returned no violations. No uploads were removed. Production configuration now requires an HTTPS origin, explicit admin settings and live Razorpay settings. Render must supply BASE_URL before deploying this revision.
