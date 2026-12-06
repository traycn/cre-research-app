"""Cross-links between records (D-23): repeat sales of one parcel, and sales <-> CMBS loans.

- Repeat sales: arm's-length sales of the same APN, in date order. Each later sale gets `prior_sale`
  with the earlier price and the annualized change (simple CAGR) between them.
- Sales <-> CMBS: same APN when the CMBS record matched a parcel, else the same normalized street
  address (`cmbs.address_key`) and city. Linked ids are stored both ways.
"""
from __future__ import annotations

import datetime as dt
import re

from pipeline.sources import cmbs as cmbs_src


def _years(a: str, b: str) -> float:
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days / 365.25


def link_repeat_sales(sales: list[dict]) -> int:
    """Annotate repeat arm's-length sales; returns how many sales got a prior sale."""
    by_apn: dict[str, list[dict]] = {}
    for r in sales:
        r["sales_on_parcel"] = 0
        by_apn.setdefault(r["apn"], []).append(r)
    linked = 0
    for rows in by_apn.values():
        for r in rows:
            r["sales_on_parcel"] = len(rows)
        arms = sorted((r for r in rows if r.get("arms_length") and r.get("est_sale_price") and r.get("sale_date")),
                      key=lambda r: r["sale_date"])
        for prev, cur in zip(arms, arms[1:]):
            yrs = _years(prev["sale_date"], cur["sale_date"])
            cagr = None
            if yrs >= 0.5:  # shorter gaps say little about appreciation (often a flip or correction deed)
                cagr = round(100 * ((cur["est_sale_price"] / prev["est_sale_price"]) ** (1 / yrs) - 1), 1)
            cur["prior_sale"] = {"id": prev["id"], "date": prev["sale_date"], "price": prev["est_sale_price"],
                                 "years": round(yrs, 2), "annualized_pct": cagr}
            linked += 1
    return linked


def _city(s: str | None) -> str:
    return re.sub(r"[^a-z]", "", (s or "").split(",")[0].lower())


def link_sales_cmbs(sales: list[dict], loans: list[dict]) -> int:
    """Link sales and CMBS records of the same property; returns the number of links."""
    by_apn: dict[str, list[dict]] = {}
    by_addr: dict[tuple, list[dict]] = {}
    for s in sales:
        s["cmbs_ids"] = []
        by_apn.setdefault(s["apn"], []).append(s)
        key = cmbs_src.address_key(s.get("address"))
        if key:
            by_addr.setdefault((key, _city(s.get("city_line"))), []).append(s)
    links = 0
    for loan in loans:
        loan["sale_ids"] = []
        found = list(by_apn.get(loan.get("apn") or "", []))
        if not found:
            key = loan.get("address_key") or cmbs_src.address_key(loan.get("address"))
            found = by_addr.get((key, _city(loan.get("city"))), []) if key else []
        for s in found:
            if s["id"] not in loan["sale_ids"]:
                loan["sale_ids"].append(s["id"])
                s["cmbs_ids"].append(loan["id"])
                links += 1
    return links
