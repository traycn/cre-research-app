"""GSA Inventory of Owned and Leased Properties (IOLP), leases in Santa Barbara County (D-27).

Source: the newest "IOLP Leases" spreadsheet on data.gov (catalog package
`inventory-of-owned-and-leased-properties-iolp`, found through the CKAN API, since the file name changes
with each release). Federal leases list the building address, rentable SF, available (vacant) SF, lease
number and lease effective/expiration dates. If a release also carries an annual rent column, rent per
RSF is derived; otherwise the leases are shown as facts (size, term, vacancy) with no rent. The build
reports which case applied.
"""
from __future__ import annotations

import datetime as dt
import io
import re

from pipeline.sources.cmbs import COUNTY_PLACES

PACKAGE_API = "https://catalog.data.gov/api/3/action/package_show?id=inventory-of-owned-and-leased-properties-iolp"
TIMEOUT = 300

COLS = {
    "location_code": r"^location code$",
    "name": r"^(real property asset name|building name|asset name)$",
    "address": r"^(street address|address)$",
    "city": r"^city$",
    "state": r"^state$",
    "zip": r"^zip( code)?$",
    "rsf": r"^(building )?rentable square feet$|^rsf$",
    "available_sf": r"^available square feet$",
    "lease_number": r"^lease number$",
    "effective": r"^lease effective date$",
    "expiration": r"^lease expiration date$",
    "asset_type": r"^real property asset type$",
    "annual_rent": r"^(annual rent|current annual rent|annual rent amount)( \(\$\))?$",
}


def _norm(h) -> str:
    return re.sub(r"\s+", " ", str(h or "")).strip().lower()


def latest_leases_url(session) -> tuple[str, str]:
    j = session.get(PACKAGE_API, timeout=60).json()
    res = [r for r in j["result"]["resources"] if re.search(r"leases", r.get("name", ""), re.I) and str(r.get("url", "")).lower().endswith(".xlsx")]
    if not res:
        raise RuntimeError("No IOLP leases spreadsheet listed on data.gov")
    res.sort(key=lambda r: r.get("last_modified") or r.get("created") or "", reverse=True)
    return res[0]["url"], res[0].get("name", "")


def _date(v) -> str | None:
    if isinstance(v, (dt.date, dt.datetime)):
        return v.date().isoformat() if isinstance(v, dt.datetime) else v.isoformat()
    s = str(v or "").strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return dt.datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _num(v):
    try:
        return float(str(v).replace(",", "").replace("$", "")) if v not in (None, "") else None
    except ValueError:
        return None


def parse_rows(rows) -> tuple[list[dict], dict]:
    """rows: iterable of tuples (header first). Returns county leases and column info."""
    it = iter(rows)
    header = [_norm(h) for h in next(it)]
    idx = {}
    for key, pat in COLS.items():
        for i, h in enumerate(header):
            if re.match(pat, h):
                idx[key] = i
                break
    for need in ("address", "city", "state", "rsf"):
        if need not in idx:
            raise ValueError(f"IOLP leases columns changed: missing {need}; header {header[:20]}")
    out = []
    for row in it:
        g = lambda k: row[idx[k]] if k in idx and idx[k] < len(row) else None  # noqa: E731
        if str(g("state") or "").strip().upper() not in ("CA", "CALIFORNIA"):
            continue
        city = str(g("city") or "").strip()
        if city.lower() not in COUNTY_PLACES:
            continue
        rsf, rent = _num(g("rsf")), _num(g("annual_rent"))
        rec = {"location_code": g("location_code"), "name": (str(g("name")).strip() if g("name") else None),
               "address": str(g("address") or "").strip(), "city": city.title(), "zip": str(g("zip") or "")[:5],
               "rsf": rsf, "available_sf": _num(g("available_sf")), "lease_number": g("lease_number"),
               "effective": _date(g("effective")), "expiration": _date(g("expiration")),
               "asset_type": g("asset_type"), "annual_rent": rent,
               "rent_per_rsf": round(rent / rsf, 2) if rent and rsf else None}
        out.append(rec)
    return out, {"columns_found": sorted(idx), "has_annual_rent": "annual_rent" in idx, "header": header}


def collect(session) -> dict:
    from openpyxl import load_workbook
    url, name = latest_leases_url(session)
    r = session.get(url, timeout=TIMEOUT)
    r.raise_for_status()
    wb = load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    leases, info = parse_rows(ws.iter_rows(values_only=True))
    return {"source_url": url, "release": name, "records": leases, **info,
            "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
