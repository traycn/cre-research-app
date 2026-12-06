"""CMBS monthly asset-level data (Form ABS-EE, Exhibit 102) for Santa Barbara County properties (D-26).

Since Reg AB II (Nov 2016), each CMBS trust files ABS-EE monthly with an XML exhibit of every loan and
property (namespace http://www.sec.gov/edgar/document/absee/cmbs/assetdata). Each property carries the
servicer's most recent financials (revenue, operating expenses, NOI, NCF, the period they cover),
physical occupancy, latest valuation, DSCR, and the loan's balance and payment status.

For each deal we already know from its offering annex (D-16), this reads the latest ABS-EE and snapshots
about 12, 24 and 36 months earlier, keeps only properties in Santa Barbara County, CA, and attaches them
to the matching CMBS record as `performance` (oldest to newest). Parsed county subsets are cached per
filing (filings never change). Requests use the SEC_USER_AGENT session and the same pacing as cmbs.py.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import xml.etree.ElementTree as ET

from pipeline.sources import cmbs

SUBMISSIONS = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
INDEX = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/index.json"
DOC = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{file}"
SNAPSHOT_MONTHS = (0, 12, 24, 36)
PARSER_VERSION = 2  # bump when parse_exhibit changes, so cached subsets are re-parsed
REFERENCE_ACCESSIONS = {"1979859": "0001888524-26-021024"}  # Benchmark 2023-B39, Nov 2026 (gated reference)

NUM = {"mostRecentRevenueAmount": "revenue", "operatingExpensesAmount": "operating_expenses",
       "mostRecentNetOperatingIncomeAmount": "noi", "mostRecentNetCashFlowAmount": "ncf",
       "mostRecentValuationAmount": "valuation", "mostRecentDebtServiceCoverageNetOperatingIncomePercentage": "dscr_noi",
       "unitsBedsRoomsNumber": "units", "netRentableSquareFeetNumber": "nra_sf"}
TXT = {"propertyName": "property_name", "propertyAddress": "address", "propertyCity": "city", "propertyCounty": "county",
       "propertyState": "state", "propertyZip": "zip", "propertyTypeCode": "property_type_code",
       "mostRecentFinancialsStartDate": "financials_start", "mostRecentFinancialsEndDate": "financials_end",
       "mostRecentValuationDate": "valuation_date", "yearBuiltNumber": "year_built"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _date(v: str | None) -> str | None:
    """'06-30-2026' -> '2026-06-30'."""
    m = re.match(r"(\d{2})-(\d{2})-(\d{4})$", v or "")
    return f"{m.group(3)}-{m.group(1)}-{m.group(2)}" if m else None


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def parse_exhibit(xml_text: str) -> list[dict]:
    """County properties from an ABS-EE CMBS asset-data exhibit, with loan-level fields."""
    root = ET.fromstring(xml_text)
    out = []
    for asset in root:
        if _local(asset.tag) != "assets":
            continue
        loan = {_local(c.tag): (c.text or "").strip() for c in asset if len(c) == 0}
        for prop in (c for c in asset if _local(c.tag) == "property"):
            p = {_local(c.tag): (c.text or "").strip() for c in prop if len(c) == 0}
            if (p.get("propertyCounty") or "").strip().lower() != "santa barbara" or p.get("propertyState") not in ("CA", "California"):
                continue
            rec = {v: p.get(k) for k, v in TXT.items()}
            rec.update({v: _num(p.get(k)) for k, v in NUM.items()})
            occ = _num(p.get("mostRecentPhysicalOccupancyPercentage"))
            rec["occupancy_pct"] = round(occ * 100, 1) if occ is not None and occ <= 1.5 else occ
            for k in ("financials_start", "financials_end", "valuation_date"):
                rec[k] = _date(rec[k])
            rec.update({"loan_number": loan.get("assetNumber"), "reporting_period_end": _date(loan.get("reportingPeriodEndDate")),
                        "balance": _num(loan.get("reportPeriodEndActualBalanceAmount")),
                        "payment_status_code": loan.get("paymentStatusLoanCode"),
                        "paid_through": _date(loan.get("paidThroughDate"))})
            # Servicers file 0 revenue / 0 NOI with no period when they haven't received financials: not real zeros.
            rec["financials_reported"] = not (not rec["revenue"] and not rec["noi"] and not rec["financials_end"])
            if not rec["financials_reported"]:
                for k in ("revenue", "operating_expenses", "noi", "ncf"):
                    rec[k] = None
            if rec["financials_start"] and rec["financials_end"]:
                days = (dt.date.fromisoformat(rec["financials_end"]) - dt.date.fromisoformat(rec["financials_start"])).days + 1
                rec["financials_months"] = round(days / 30.44)
            out.append(rec)
    return out


def absee_filings(session, cik: str) -> list[dict]:
    j = cmbs._get(session, SUBMISSIONS.format(cik=int(cik))).json()
    r = j.get("filings", {}).get("recent", {})
    rows = [{"acc": a, "date": d} for a, d, f in zip(r.get("accessionNumber", []), r.get("filingDate", []), r.get("form", []))
            if f == "ABS-EE"]
    return sorted(rows, key=lambda x: x["date"], reverse=True)


def pick_snapshots(filings: list[dict], months=SNAPSHOT_MONTHS) -> list[dict]:
    """Latest filing, then the filing closest to each N months earlier (no duplicates)."""
    if not filings:
        return []
    latest = dt.date.fromisoformat(filings[0]["date"])
    chosen = []
    for m in months:
        target = latest - dt.timedelta(days=round(m * 30.44))
        best = min(filings, key=lambda f: abs((dt.date.fromisoformat(f["date"]) - target).days))
        if abs((dt.date.fromisoformat(best["date"]) - target).days) <= 45 and best not in chosen:
            chosen.append(best)
    return chosen


def county_subset(session, cik: str, acc: str) -> dict:
    """Cached {"source_url", "properties": [...]} for one filing."""
    cmbs.CACHE.mkdir(parents=True, exist_ok=True)
    path = cmbs.CACHE / f"absee-v{PARSER_VERSION}-{cik}-{acc}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    nodash = acc.replace("-", "")
    idx = cmbs._get(session, INDEX.format(cik=cik, acc=nodash)).json()
    names = [i["name"] for i in idx.get("directory", {}).get("item", [])]
    xml_name = next((n for n in names if re.search(r"(ex|exh)[-_]?102.*\.xml$", n, re.I)), None)
    if not xml_name:
        blob = {"source_url": None, "properties": []}
    else:
        url = DOC.format(cik=cik, acc=nodash, file=xml_name)
        blob = {"source_url": url, "properties": parse_exhibit(cmbs._get(session, url).text)}
    path.write_text(json.dumps(blob), encoding="utf-8")
    return blob


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def matches(rec: dict, prop: dict) -> bool:
    if _norm(rec.get("property_name")) and _norm(rec.get("property_name")) == _norm(prop.get("property_name")):
        return True
    a, b = cmbs.address_key(rec.get("address")), cmbs.address_key(prop.get("address"))
    return bool(a and a == b and _norm(rec.get("city")) == _norm(prop.get("city")))


def cik_of(url: str | None) -> str | None:
    m = re.search(r"/edgar/data/(\d+)/", url or "")
    return m.group(1) if m else None


def attach(session, records: list[dict]) -> dict:
    """Attach `performance` snapshots to CMBS records; returns stats (errors are collected, not raised)."""
    by_cik: dict[str, list[dict]] = {}
    for r in records:
        for url in [r.get("source_url")] + [a.get("source_url") for a in r.get("also_in") or []]:
            c = cik_of(url)
            if c:
                by_cik.setdefault(c, []).append(r)
    stats = {"deals": len(by_cik), "filings_read": 0, "records_with_performance": 0, "errors": [], "reference": None,
             "reference_expected": False}
    for cik, recs in by_cik.items():
        try:
            filings = absee_filings(session, cik)
        except Exception as exc:  # noqa: BLE001
            stats["errors"].append({"cik": cik, "error": str(exc)[:200]})
            continue
        picks = pick_snapshots(filings)
        ref = REFERENCE_ACCESSIONS.get(cik)
        if ref:
            stats["reference_expected"] = True
        if ref and all(f["acc"] != ref for f in picks):
            picks.append({"acc": ref, "date": None, "reference_only": True})
        for f in picks:
            try:
                blob = county_subset(session, cik, f["acc"])
            except Exception as exc:  # noqa: BLE001
                stats["errors"].append({"cik": cik, "acc": f["acc"], "error": str(exc)[:200]})
                continue
            stats["filings_read"] += 1
            for prop in blob["properties"]:
                snap = {**prop, "filed": f["date"], "accession": f["acc"], "source_url": blob["source_url"]}
                if f["acc"] == ref:
                    stats["reference"] = stats["reference"] or snap
                if f.get("reference_only"):
                    continue
                for r in recs:
                    if matches(r, prop):
                        perf = r.setdefault("performance", [])
                        if not any(s["accession"] == f["acc"] for s in perf):
                            perf.append(snap)
    for r in records:
        if r.get("performance"):
            r["performance"].sort(key=lambda s: (s.get("reporting_period_end") or "", s.get("filed") or ""))
            stats["records_with_performance"] += 1
    return stats
