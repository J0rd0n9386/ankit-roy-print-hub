# Ankit Roy Print Hub — Cyberzone ₹1 live order test plan

Run only after the cleanup and production checks are approved and complete. First set a legitimate ₹1 quote using Cyberzone's approved rates; record the original rates for restoration. Use a harmless one-page PDF with no personal data. Use the verified production QR poster and a real customer device.

1. **Scan QR.** Confirm HTTPS, the production `/p/<cyberzone-slug>` URL, Cyberzone name, correct recipient and live quote. Stop if a demo shop or localhost appears.
2. **Upload.** Submit the one-page PDF. Confirm the file limit/type handling, ₹1 total, correct copies/pages, and that one new order appears only under Cyberzone. Record order code and payment/order IDs privately.
3. **Pay live.** Pay ₹1 via live Razorpay. Confirm the Razorpay dashboard is in live mode, correct merchant account, one captured payment, valid webhook delivery/signature and `PAID`/queued state. Do not retry payment blindly if the page stalls; reconcile first.
4. **Agent and print.** Confirm the Cyberzone agent says “Online and ready,” receives exactly one job, downloads the correct file, selects the intended printer, and prints exactly one page. Check no duplicate on polling/reconnect.
5. **Completion.** Confirm status `COMPLETED` in customer tracker and dashboard, one order counted, ₹1 revenue according to dashboard reporting rules, and customer PDF removed from server and agent temporary storage on schedule.
6. **Refund.** Initiate a full ₹1 refund in the Razorpay live dashboard, record refund ID privately, confirm payment state there and bank/customer notification. Check whether application revenue reports reflect refunds; current schema has no refund table or refund route, so manually annotate the test and reconcile reports if they do not.

**Rollback:** if payment or print fails, stop the agent/job, avoid repeated charging or printing, preserve order/payment IDs and logs, and refund any captured payment through Razorpay. Restore original Cyberzone rates. Do not delete the real test order as “demo”; retain it as an auditable live financial record and exclude it from a zero-revenue expectation after the test.
