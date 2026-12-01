"""Authoritative server-side pricing validation, page range expansion, and snapshot calculation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from fastapi import HTTPException, status

_UPI_RE = re.compile(r"^[a-zA-Z0-9._-]{2,64}@[a-zA-Z0-9.-]{2,64}$")


def validate_rate_decimal(value: Any, *, field_name: str = "rate") -> Decimal:
    """Validate a monetary rate in [0, 1000] with at most 2 decimal places."""
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a valid number",
        ) from exc

    if not dec.is_finite():
        raise HTTPException(status_code=400, detail=f"{field_name} must be finite")
    if dec < Decimal("0") or dec > Decimal("1000"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be between 0 and 1000",
        )
    if dec.as_tuple().exponent < -2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} supports at most 2 decimal places",
        )
    return dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_upi_id(upi_id: str) -> str:
    clean = (upi_id or "").strip()
    if not clean:
        return ""
    if not _UPI_RE.match(clean):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid UPI ID format (expected handle@bank)",
        )
    return clean


def count_billed_pages(total_document_pages: int, custom_pages: str | None) -> int:
    """Expand and count distinct valid pages selected by `custom_pages`."""
    if total_document_pages < 1:
        raise HTTPException(status_code=400, detail="Document must contain at least 1 page")
    raw = (custom_pages or "").replace(" ", "").strip()
    if not raw or raw.lower() == "none":
        return total_document_pages

    selected: set[int] = set()
    for part in raw.split(","):
        if not part:
            raise HTTPException(status_code=400, detail="Invalid custom page range syntax")
        if "-" in part:
            bounds = part.split("-")
            if len(bounds) != 2 or not bounds[0].isdigit() or not bounds[1].isdigit():
                raise HTTPException(status_code=400, detail=f"Invalid page range: {part}")
            start, end = int(bounds[0]), int(bounds[1])
            if start < 1 or end < start or end > total_document_pages:
                raise HTTPException(
                    status_code=400,
                    detail=f"Page range {part} exceeds document length ({total_document_pages} pages)",
                )
            selected.update(range(start, end + 1))
        else:
            if not part.isdigit():
                raise HTTPException(status_code=400, detail=f"Invalid page number: {part}")
            page_num = int(part)
            if page_num < 1 or page_num > total_document_pages:
                raise HTTPException(
                    status_code=400,
                    detail=f"Page {page_num} exceeds document length ({total_document_pages} pages)",
                )
            selected.add(page_num)

    if not selected:
        raise HTTPException(status_code=400, detail="At least one page must be selected")
    return len(selected)


@dataclass(frozen=True)
class PriceQuote:
    """Immutable pricing breakdown calculated by the server."""

    total_pages: int
    billed_pages: int
    copies: int
    color_mode: str
    duplex_mode: str
    paper_size: str
    rate_bw_snapshot: float
    rate_color_snapshot: float
    duplex_discount_snapshot: float
    a3_multiplier_snapshot: float
    unit_page_rate: float
    total_amount: float
    breakdown_json: str


def calculate_order_quote(
    *,
    shop: dict[str, Any],
    total_document_pages: int,
    copies: int,
    color_mode: str,
    duplex_mode: str = "simplex",
    paper_size: str = "A4",
    custom_pages: str | None = None,
) -> PriceQuote:
    """Compute authoritative server price using the shop's current rates."""
    if copies < 1 or copies > 500:
        raise HTTPException(status_code=400, detail="Copies must be between 1 and 500")

    norm_color = "color" if str(color_mode or "bw").strip().lower() in {"color", "colour"} else "bw"
    duplex_aliases = {
        "none": "simplex",
        "simplex": "simplex",
        "long": "duplexlong",
        "duplex": "duplexlong",
        "duplexlong": "duplexlong",
        "short": "duplexshort",
        "duplexshort": "duplexshort",
    }
    raw_duplex = str(duplex_mode or "simplex").strip().lower()
    if raw_duplex not in duplex_aliases:
        raise HTTPException(status_code=400, detail="Unsupported duplex mode")
    norm_duplex = duplex_aliases[raw_duplex]

    norm_paper = str(paper_size or "A4").strip().upper()
    if norm_paper not in {"A3", "A4", "A5", "A6", "A7", "LETTER", "LEGAL"}:
        raise HTTPException(status_code=400, detail="Unsupported paper size")

    billed_pages = count_billed_pages(total_document_pages, custom_pages)

    rate_bw = Decimal(str(shop["rate_bw"])).quantize(Decimal("0.01"))
    if ((norm_color == "color" and not shop.get("allow_color", True))
            or (norm_duplex != "simplex" and not shop.get("allow_duplex", True))
            or (norm_paper != "A4" and not shop.get("allow_" + norm_paper.lower(), True))):
        raise HTTPException(status_code=400, detail="This shop does not offer the selected print option")
    rate_color = Decimal(str(shop["rate_color"])).quantize(Decimal("0.01"))
    duplex_disc = Decimal(str(shop.get("duplex_discount") or 0)).quantize(Decimal("0.01"))
    a3_mult = Decimal(str(shop.get("a3_multiplier") or 2.0)).quantize(Decimal("0.01"))

    base_rate = rate_color if norm_color == "color" else rate_bw
    if norm_paper == "A3":
        base_rate = (base_rate * a3_mult).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    if norm_duplex != "simplex" and billed_pages > 1:
        effective_rate = max(Decimal("0.00"), base_rate - duplex_disc)
    else:
        effective_rate = base_rate

    total_amount = (
        effective_rate * Decimal(billed_pages) * Decimal(copies)
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    breakdown = {
        "basePerPage": float(rate_color if norm_color == "color" else rate_bw),
        "paperSize": norm_paper,
        "a3Multiplier": float(a3_mult) if norm_paper == "A3" else 1.0,
        "duplexMode": norm_duplex,
        "duplexDiscountPerPage": float(duplex_disc) if norm_duplex != "simplex" and billed_pages > 1 else 0.0,
        "effectivePageRate": float(effective_rate),
        "billedPages": billed_pages,
        "copies": copies,
        "totalAmount": float(total_amount),
    }

    return PriceQuote(
        total_pages=total_document_pages,
        billed_pages=billed_pages,
        copies=copies,
        color_mode=norm_color,
        duplex_mode=norm_duplex,
        paper_size=norm_paper,
        rate_bw_snapshot=float(rate_bw),
        rate_color_snapshot=float(rate_color),
        duplex_discount_snapshot=float(duplex_disc),
        a3_multiplier_snapshot=float(a3_mult),
        unit_page_rate=float(effective_rate),
        total_amount=float(total_amount),
        breakdown_json=json.dumps(breakdown),
    )
