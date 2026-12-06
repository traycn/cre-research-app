"""Comp database from GitHub Issue form submissions (label "comp").

The parser reads the issue form itself (.github/ISSUE_TEMPLATE/comp-submission.yml)
to map rendered "### Label" sections to field ids, so the form and parser can't drift.

Inclusion rules:
  - the permission checkbox is ticked ("- [X]"), and
  - the issue is not labeled "rejected".
A "verified" label marks a comp as checked by a maintainer.

Rents are normalized to the IREM grid basis: annual $/RSF (multifamily: $/unit/month),
effective rent = base - concessions + pass-throughs + tenant-paid improvements.
"""
from __future__ import annotations

import datetime as dt
import pathlib
import re

import requests
import yaml

FORM = pathlib.Path(__file__).resolve().parents[2] / ".github" / "ISSUE_TEMPLATE" / "comp-submission.yml"
API = "https://api.github.com/repos/{repo}/issues"
NO_RESPONSE = "_No response_"
TYPE_KEYS = {"Office": "office", "Industrial": "industrial", "Retail": "retail", "Multifamily": "multifamily",
             "Land": "land", "Other": "other"}


def form_labels(form_path: pathlib.Path = FORM) -> dict[str, str]:
    """label -> id for every input in the issue form."""
    spec = yaml.safe_load(form_path.read_text(encoding="utf-8"))
    return {b["attributes"]["label"]: b["id"] for b in spec["body"] if b.get("id")}


def parse_body(body: str, labels: dict[str, str]) -> dict[str, str]:
    """Split a rendered issue-form body into {field_id: text}."""
    out: dict[str, str] = {}
    sections = re.split(r"^### ", body or "", flags=re.M)
    for sec in sections[1:]:
        title, _, value = sec.partition("\n")
        key = labels.get(title.strip())
        if not key:
            continue
        value = value.strip()
        out[key] = "" if value == NO_RESPONSE else value
    return out


def _number(text: str | None) -> float | None:
    if not text:
        return None
    t = text.replace(",", "").replace("$", "").strip().lower()
    m = re.search(r"-?\d+(?:\.\d+)?", t)
    if not m:
        return None
    x = float(m.group())
    if re.search(r"\d\s*(m|mm|million)\b", t):
        x *= 1_000_000
    elif re.search(r"\d\s*(k|thousand)\b", t):
        x *= 1_000
    return x


def _apn(text: str | None) -> str | None:
    d = re.sub(r"\D", "", text or "")
    return f"{d[:3]}-{d[3:6]}-{d[6:]}" if len(d) == 9 else None


def _date(text: str | None) -> str | None:
    try:
        return dt.date.fromisoformat((text or "").strip()[:10]).isoformat()
    except ValueError:
        return None


def normalize(raw: dict[str, str]) -> dict:
    """Typed, normalized comp fields plus the raw text kept alongside."""
    ptype = TYPE_KEYS.get(raw.get("property_type", ""), None)
    period = raw.get("rent_period", "")
    factor = 12 if period == "Per SF per month" else 1          # monthly $/SF -> annual
    unit = "per unit per month" if period == "Per unit per month" else ("per annual rentable square foot" if period else None)

    def rent_part(k):
        v = _number(raw.get(k))
        return None if v is None else round(v * factor, 2)

    base = rent_part("base_rent")
    parts = {k: rent_part(k) for k in ("concessions", "pass_throughs", "tenant_improvements")}
    effective = None if base is None else round(base - (parts["concessions"] or 0) + (parts["pass_throughs"] or 0)
                                                + (parts["tenant_improvements"] or 0), 2)
    price, noi = _number(raw.get("sale_price")), _number(raw.get("noi"))
    cap = _number(raw.get("cap_rate"))
    derived_cap = round(100 * noi / price, 2) if price and noi else None
    sf = _number(raw.get("building_sf"))
    return {
        "comp_type": (raw.get("comp_type") or "").lower() or None,
        "property_type": ptype,
        "apn": _apn(raw.get("apn")),
        "address": (raw.get("address") or "").strip(),
        "status": raw.get("status") or None,
        "date": _date(raw.get("date")),
        "building_sf": sf, "rsf": _number(raw.get("rsf")), "usf": _number(raw.get("usf")),
        "load_factor": round(_number(raw.get("rsf")) / _number(raw.get("usf")), 3) if _number(raw.get("rsf")) and _number(raw.get("usf")) else None,
        "year_built": raw.get("year_built") or None,
        "sale_price": price, "price_per_sf": round(price / sf, 2) if price and sf else None,
        "noi": noi, "noi_basis": raw.get("noi_basis") or None,
        "cap_rate": cap, "cap_basis": raw.get("cap_basis") or None, "cap_rate_from_noi": derived_cap,
        "rent": {"base": base, **parts, "effective": effective, "unit": unit, "lease_type": raw.get("lease_type") or None,
                 "entered_period": period or None},
        "term_months": _number(raw.get("term_months")),
        "days_on_market": _number(raw.get("days_on_market")),
        "features": raw.get("features") or None,
        "source": raw.get("source") or None,
    }


def problems(comp: dict) -> list[str]:
    """Checks shown with each comp (not exclusions)."""
    out = []
    if not comp["apn"]:
        out.append("APN missing or not 9 digits")
    if not comp["date"]:
        out.append("Date missing or not YYYY-MM-DD")
    if comp["comp_type"] == "sale" and comp["sale_price"] is None:
        out.append("Sale comp without a sale price")
    if comp["comp_type"] == "lease" and comp["rent"]["base"] is None:
        out.append("Lease comp without base rent")
    if comp["rent"]["base"] is not None and not comp["rent"]["entered_period"]:
        out.append("Rent entered without a period")
    if comp["cap_rate"] is not None and comp["cap_rate_from_noi"] is not None and abs(comp["cap_rate"] - comp["cap_rate_from_noi"]) > 0.25:
        out.append(f"Stated cap rate {comp['cap_rate']}% differs from NOI / price = {comp['cap_rate_from_noi']}%")
    return out


def from_issues(issues: list[dict], labels: dict[str, str] | None = None) -> tuple[list[dict], list[dict]]:
    """Return (included comps, excluded [{number, reason}])."""
    labels = labels or form_labels()
    comps, excluded = [], []
    for it in issues:
        if "pull_request" in it:
            continue
        names = {lb["name"] if isinstance(lb, dict) else lb for lb in it.get("labels", [])}
        if "comp" not in names:
            continue
        if "rejected" in names:
            excluded.append({"number": it["number"], "reason": "labeled rejected"})
            continue
        body = it.get("body") or ""
        if not re.search(r"^- \[[xX]\] I have the right to share", body, flags=re.M):
            excluded.append({"number": it["number"], "reason": "permission not granted"})
            continue
        raw = parse_body(body, labels)
        comp = normalize(raw)
        comp.update({
            "id": it["number"], "url": it.get("html_url"),
            "submitted_by": (it.get("user") or {}).get("login"),
            "submitted_at": it.get("created_at"), "updated_at": it.get("updated_at"),
            "verified": "verified" in names, "state": it.get("state"),
        })
        comp["problems"] = problems(comp)
        comps.append(comp)
    return comps, excluded


def fetch_issues(session: requests.Session, repo: str, token: str | None = None) -> list[dict]:
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    out, page = [], 1
    while True:
        r = session.get(API.format(repo=repo), params={"labels": "comp", "state": "all", "per_page": 100, "page": page},
                        headers=headers, timeout=60)
        r.raise_for_status()
        batch = r.json()
        out += batch
        if len(batch) < 100:
            return out
        page += 1
