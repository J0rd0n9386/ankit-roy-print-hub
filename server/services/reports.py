"""Date-range reporting, CSV, and Excel (.xlsx) export for shopkeepers."""

from __future__ import annotations

import csv
import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font

from server.db import ServerDatabase


def get_shop_report_data(
    db: ServerDatabase,
    *,
    shop_id: int,
    from_date: str,
    to_date: str,
) -> dict[str, Any]:
    """Return summary totals and order rows strictly filtered to `shop_id`."""
    start_ts = f"{from_date}T00:00:00"
    end_ts = f"{to_date}T23:59:59"
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT order_code, customer_name, customer_phone, payment_method, payment_status,
                   upi_utr, print_status, copies, color_mode, duplex_mode, paper_size,
                   total_pages, billed_pages, rate_bw_snapshot, rate_color_snapshot,
                   calculated_amount, created_at
            FROM orders
            WHERE shop_id = ? AND created_at >= ? AND created_at <= ?
            ORDER BY id DESC
            """,
            (shop_id, start_ts, end_ts),
        ).fetchall()

    orders = [dict(r) for r in rows]
    completed = [o for o in orders if o["print_status"] == "COMPLETED"]
    total_orders = len(completed)
    total_pages = sum(int(o["billed_pages"]) * int(o["copies"]) for o in completed)
    bw_pages = sum(
        int(o["billed_pages"]) * int(o["copies"]) for o in completed if o["color_mode"] != "color"
    )
    color_pages = sum(
        int(o["billed_pages"]) * int(o["copies"]) for o in completed if o["color_mode"] == "color"
    )
    earnings = round(sum(float(o["calculated_amount"]) for o in completed), 2)

    by_payment: dict[str, float] = {"UPI": 0.0, "RAZORPAY": 0.0, "COUNTER": 0.0}
    for o in completed:
        pm = o["payment_method"]
        by_payment[pm] = round(by_payment.get(pm, 0.0) + float(o["calculated_amount"]), 2)

    return {
        "fromDate": from_date,
        "toDate": to_date,
        "summary": {
            "orders": total_orders,
            "pages": total_pages,
            "bwPages": bw_pages,
            "colorPages": color_pages,
            "earnings": earnings,
            "byPaymentMethod": by_payment,
        },
        "orders": orders,
    }


def render_report_csv(report: dict[str, Any]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Order Code",
            "Date",
            "Customer",
            "Payment Method",
            "Payment Status",
            "UPI UTR",
            "Print Status",
            "Color",
            "Paper",
            "Duplex",
            "Billed Pages",
            "Copies",
            "Rate BW Snapshot",
            "Rate Color Snapshot",
            "Amount (INR)",
        ]
    )
    for o in report["orders"]:
        writer.writerow(
            [
                o["order_code"],
                o["created_at"],
                o["customer_name"] or "-",
                o["payment_method"],
                o["payment_status"],
                o["upi_utr"] or "",
                o["print_status"],
                o["color_mode"],
                o["paper_size"],
                o["duplex_mode"],
                o["billed_pages"],
                o["copies"],
                o["rate_bw_snapshot"],
                o["rate_color_snapshot"],
                f"{float(o['calculated_amount']):.2f}",
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


def render_report_xlsx(shop_name: str, report: dict[str, Any]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Print Orders"

    bold = Font(bold=True)
    ws.append([f"Ankit Roy Print Report - {shop_name}", f"{report['fromDate']} to {report['toDate']}"])
    ws["A1"].font = bold
    s = report["summary"]
    ws.append(
        [
            "Completed Orders",
            s["orders"],
            "Total Pages",
            s["pages"],
            "B&W Pages",
            s["bwPages"],
            "Color Pages",
            s["colorPages"],
            "Earnings (INR)",
            s["earnings"],
        ]
    )
    ws.append([])

    headers = [
        "Order Code",
        "Created At",
        "Customer",
        "Phone",
        "Payment Method",
        "Payment Status",
        "UPI UTR",
        "Print Status",
        "Color Mode",
        "Paper Size",
        "Duplex",
        "Billed Pages",
        "Copies",
        "BW Rate Snapshot",
        "Color Rate Snapshot",
        "Amount (INR)",
    ]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        ws.cell(row=4, column=col_idx).font = bold

    for o in report["orders"]:
        ws.append(
            [
                o["order_code"],
                o["created_at"],
                o["customer_name"] or "-",
                o["customer_phone"] or "-",
                o["payment_method"],
                o["payment_status"],
                o["upi_utr"] or "",
                o["print_status"],
                o["color_mode"],
                o["paper_size"],
                o["duplex_mode"],
                o["billed_pages"],
                o["copies"],
                o["rate_bw_snapshot"],
                o["rate_color_snapshot"],
                float(o["calculated_amount"]),
            ]
        )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
