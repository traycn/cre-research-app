"""CMBS loan records for county properties, from SEC EDGAR.

CMBS offerings file an Annex A-1 ("Certain Characteristics of the Mortgage Loans
and Mortgaged Properties") with each property's address, type, year built, size,
occupancy, historical and underwritten NOI, appraised value, largest tenants and,
for acquisitions, the purchase price.

Discovery: EDGAR full-text search for annex documents that mention the county
together with underwritten NOI. Parsing: the annex is one wide table split into
many narrow HTML tables; rows are stitched back together by (loan id, property
name), and columns are mapped by normalized header patterns (footnote markers
and units stripped). Fields that can't be mapped are listed, not guessed.

SEC fair-access rules: declared User-Agent (SEC_USER_AGENT env, should include
a contact), <=10 requests/second. Filings are immutable, so downloads are cached.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import pathlib
import re
import time
from html.parser import HTMLParser

import requests

FTS = "https://efts.sec.gov/LATEST/search-index"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{file}"
QUERIES = ('"Santa Barbara" "Underwritten Net Operating Income"', '"Santa Barbara" "Underwritten NOI"',
           *(f'"{c}, CA" "Underwritten"' for c in ("Goleta", "Santa Maria", "Lompoc", "Carpinteria", "Buellton",
                                                    "Solvang", "Montecito", "Orcutt")))
# Places in Santa Barbara County, for annex rows that give a city but no county.
COUNTY_PLACES = {"santa barbara", "goleta", "santa maria", "lompoc", "carpinteria", "buellton", "solvang", "montecito",
                 "orcutt", "isla vista", "guadalupe", "santa ynez", "los alamos", "los olivos", "summerland", "new cuyama",
                 "vandenberg village", "mission hills", "ballard"}
FORMS = "FWP,424B2,424B5,424H"
DEFAULT_UA = "cre-research-app (github.com/traycn/cre-research-app) GitHub Actions"
CACHE = pathlib.Path(os.environ.get("SEC_CACHE_DIR", ".cache/sec"))
TIMEOUT = 120

# canonical field -> regex on normalized header text
FIELDS = {
    "loan_id": r"^(loan id number|loan id|mortgage loan number|loan no|loan number|loan #|#)$",
    "property_name": r"^property name$",
    "address": r"^(address|street address|property address)$",
    "city": r"^city$",
    "county": r"^county$",
    "state": r"^state$",
    "zip": r"^zip( code)?$",
    "property_type": r"^(general property type|property type|type)$",
    "property_subtype": r"^(detailed property type|specific property type|property subtype)$",
    "year_built": r"^year built$",
    "year_renovated": r"^year renovated$",
    "units": r"^(number of units|units|net rentable area|net rentable square feet|total sf/units/rooms/pads|sf/units/rooms)$",
    "unit_of_measure": r"^units? of measure$",
    "occupancy_pct": r"^(leased occupancy|occupancy rate|occupancy|physical occupancy)$",
    "occupancy_date": r"^(occupancy date|occupancy rate as-of date|occupancy as-of date)$",
    "appraised_value": r"^(appraised value|appraisal value)$",
    "appraisal_date": r"^(appraisal date|appraised value as-of date|appraisal as-of date|appraisal valuation date)$",
    "most_recent_noi": r"^most recent noi$",
    "most_recent_noi_date": r"^most recent noi date$",
    "uw_noi": r"^(underwritten net operating income|underwritten noi|uw noi)$",
    "uw_egi": r"^(underwritten egi|underwritten effective gross income|underwritten revenues?|uw revenues?|uw egi)$",
    "uw_expenses": r"^(underwritten expenses|underwritten total expenses|uw expenses|uw total expenses)$",
    "most_recent_egi": r"^(most recent egi|most recent effective gross income|most recent revenues?)$",
    "most_recent_expenses": r"^(most recent expenses|most recent total expenses)$",
    "uw_ncf": r"^(underwritten net cash flow|underwritten ncf|uw ncf)$",
    "uw_occupancy_pct": r"^(underwritten economic occupancy|underwritten occupancy rate|uw occupancy)$",
    "purchase_price": r"^uses: purchase price$",
    "loan_purpose": r"^loan purpose$",
    "largest_tenant": r"^largest tenant$",
    "largest_tenant_sf": r"^largest tenant sf$",
    "largest_tenant_lease_exp": r"^largest tenant lease expiration( date)?$",
    "flood_zone": r"^flood zone$",
    "in_qoz": r"^property located within a qualified opportunity zone \(y/n\)$",
}
NUMERIC = {"units", "occupancy_pct", "appraised_value", "most_recent_noi", "uw_noi", "uw_ncf",
           "uw_occupancy_pct", "purchase_price", "largest_tenant_sf",
           "uw_egi", "uw_expenses", "most_recent_egi", "most_recent_expenses"}
SF_UNITS = re.compile(r"^(sf|sq\.? ?ft\.?|square feet|nra)$", re.I)
KEY_FIELDS = ("uw_noi", "appraised_value", "appraisal_date", "occupancy_pct", "year_built", "units")


def norm_header(h: str) -> str:
    h = re.sub(r"\s+", " ", h or "").strip().lower()
    h = re.sub(r"\((\d+[a-z]?)(,\s*\d+[a-z]?)*\)", "", h)          # footnote markers like (2) or (8)(11)
    h = h.replace("($)", "").replace("(%)", "").replace("(x)", "")
    return re.sub(r"\s+", " ", h).strip(" :")


def canonical(h: str) -> str | None:
    n = norm_header(h)
    for key, pat in FIELDS.items():
        if re.match(pat, n):
            return key
    return None


def to_number(v: str | None) -> float | None:
    if v is None:
        return None
    s = v.replace(",", "").replace("$", "").replace("%", "").strip()
    if not s or s.upper() in {"NAP", "NAV", "N/A", "NA", "-", "—"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


class _Tables(HTMLParser):
    """Collect every table as a list of rows of cell texts."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(re.sub(r"\s+", " ", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None and self.tables:
            self.tables[-1].append(self._row)
            self._row = None


def parse_annex(html: str) -> list[dict]:
    """Stitch the annex's split tables into one record per (loan id, property name)."""
    p = _Tables()
    p.feed(html)
    records: dict[tuple, dict] = {}
    order: list[tuple] = []
    for table in p.tables:
        hi = next((i for i, r in enumerate(table) if any(norm_header(c) == "property name" for c in r)), None)
        if hi is None:
            continue
        header = table[hi]
        cols = [canonical(h) for h in header]
        try:
            pidx = cols.index("property_name")
        except ValueError:
            continue
        idx = cols.index("loan_id") if "loan_id" in cols else 0
        for row in table[hi + 1:]:
            if len(row) <= pidx or not row[pidx]:
                continue
            key = (row[idx] if idx < len(row) else "", row[pidx])
            rec = records.get(key)
            if rec is None:
                rec = records[key] = {"_unmapped": set()}
                order.append(key)
            for i, cell in enumerate(row):
                if not cell or i >= len(cols):
                    continue
                if cols[i]:
                    rec.setdefault(cols[i], cell)
                elif header[i] if i < len(header) else "":
                    rec["_unmapped"].add(norm_header(header[i]))
    out = []
    for k in order:
        r = records[k]
        r.pop("_unmapped", None)
        out.append(r)
    return out


def in_county(rec: dict, county: str = "Santa Barbara", state=("California", "CA")) -> bool:
    if (rec.get("state") or "").strip() not in state:
        return False
    c = (rec.get("county") or "").strip().lower()
    if c:
        return c == county.lower()
    return (rec.get("city") or "").strip().lower() in COUNTY_PLACES  # no county column: fall back to the city


def finalize(rec: dict, filing: dict) -> dict:
    """Typed record with derived metrics and provenance."""
    out = {k: rec.get(k) for k in FIELDS if k != "loan_id"}
    for k in NUMERIC:
        out[k] = to_number(rec.get(k))
    noi, val, price = out["uw_noi"], out["appraised_value"], out["purchase_price"]
    out["uw_noi_to_appraised_value_pct"] = round(100 * noi / val, 2) if noi and val else None
    out["uw_noi_to_purchase_price_pct"] = round(100 * noi / price, 2) if noi and price else None
    out["appraised_value_per_unit"] = round(val / out["units"], 2) if val and out["units"] else None
    out.update(per_size(out))
    out["missing"] = [k for k in KEY_FIELDS if out.get(k) in (None, "")]
    out.update({"deal": filing["deal"], "form": filing["form"], "filed": filing["date"], "source_url": filing["url"]})
    out["id"] = hashlib.sha1(f"{filing['url']}|{rec.get('loan_id')}|{rec.get('property_name')}".encode()).hexdigest()[:12]
    return out


def _get(session, url, params=None):
    for attempt in range(3):
        r = session.get(url, params=params, timeout=TIMEOUT)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2 * (attempt + 1))
            continue
        r.raise_for_status()
        time.sleep(0.15)
        return r
    r.raise_for_status()
    return r


def discover(session) -> list[dict]:
    found: dict[str, dict] = {}
    for q in QUERIES:
        start, total = 0, 1
        while start < total and start < 1000:
            j = _get(session, FTS, {"q": q, "forms": FORMS, "from": start}).json()
            total = j["hits"]["total"]["value"]
            for h in j["hits"]["hits"]:
                acc, _, file = h["_id"].partition(":")
                if not re.search(r"anx|annex", file, re.I):
                    continue
                cik = str(int((h["_source"].get("ciks") or ["0"])[0]))
                url = ARCHIVE.format(cik=cik, acc=acc.replace("-", ""), file=file)
                found[url] = {"url": url, "form": h["_source"].get("form"), "date": h["_source"].get("file_date"),
                              "deal": re.sub(r"\s*\(CIK.*$", "", (h["_source"].get("display_names") or [""])[0])}
            start += 100
    return sorted(found.values(), key=lambda f: f["date"] or "")


def fetch_doc(session, url: str) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (hashlib.sha1(url.encode()).hexdigest() + ".html")
    if path.exists():
        return path.read_text(encoding="utf-8", errors="replace")
    text = _get(session, url).text
    path.write_text(text, encoding="utf-8")
    return text


def collect(session=None) -> dict:
    session = session or requests.Session()
    CACHE.mkdir(parents=True, exist_ok=True)
    session.headers["User-Agent"] = os.environ.get("SEC_USER_AGENT") or DEFAULT_UA
    filings = discover(session)
    records, errors = [], []
    for f in filings:
        try:
            for rec in parse_annex(fetch_doc(session, f["url"])):
                if in_county(rec):
                    records.append(finalize(rec, f))
        except Exception as exc:  # noqa: BLE001 - one bad filing shouldn't stop the rest
            errors.append({"url": f["url"], "error": str(exc)[:200]})
    return {"records": records, "filings_searched": len(filings), "errors": errors,
            "queries": list(QUERIES), "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}


_SUFFIX = {"STREET": "ST", "ROAD": "RD", "AVENUE": "AVE", "DRIVE": "DR", "BOULEVARD": "BLVD", "LANE": "LN",
           "COURT": "CT", "PLACE": "PL", "PARKWAY": "PKWY", "HIGHWAY": "HWY", "CIRCLE": "CIR", "WAY": "WAY"}
_DIR = {"NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}


def address_key(addr: str | None) -> str | None:
    """First house number + street, normalized like county situs (e.g. '401 STORKE RD').

    Handles number lists before one street: '249 and 301 Verano Drive' -> '249 VERANO DR',
    '808, 812-814 State Street; 813 Anacapa' -> '808 STATE ST'.
    """
    if not addr:
        return None
    seg = addr.split(";")[0]
    m = re.match(r"\s*(\d+)", seg)
    if not m:
        return None
    street = re.sub(r"^[\d\s,&\-–]+(?:and\s+[\d\s,&\-–]+)*", "", seg).strip()
    if not street:
        return None
    words = re.sub(r"[.,]", " ", street).upper().split()
    words = [_DIR.get(w, _SUFFIX.get(w, w)) for w in words]
    return f"{m.group(1)} {' '.join(words)}"


def record_id(r: dict) -> str:
    """Stable id from the filing URL and property name (survives rebuilds)."""

    return "cmbs-" + hashlib.sha1(f"{r.get('source_url')}|{r.get('property_name')}".encode()).hexdigest()[:10]


def dedupe(records: list[dict]) -> list[dict]:
    """Merge the same loan reported in several deals (pari passu notes): same property and the same
    underwritten NOI and appraised value. Keeps the most complete row (then the newest filing) and
    lists the other deals in `also_in`. Different NOI or value (e.g. a later refinance) stays separate."""
    def prop_key(r):
        k = address_key(r.get("address")) or re.sub(r"[^a-z0-9]", "", (r.get("property_name") or "").lower())
        return (k, re.sub(r"[^a-z]", "", (r.get("city") or "").lower()), r.get("uw_noi"), r.get("appraised_value"))
    groups: dict = {}
    for r in records:
        groups.setdefault(prop_key(r), []).append(r)
    out = []
    for rows in groups.values():
        rows.sort(key=lambda r: (len(r.get("missing") or []), -int(re.sub(r"\D", "", r.get("filed") or "0") or 0)))
        keep = dict(rows[0])
        keep["also_in"] = [{"deal": r.get("deal"), "filed": r.get("filed"), "source_url": r.get("source_url")} for r in rows[1:]]
        out.append(keep)
    return out


def per_size(rec: dict) -> dict:
    """$/SF/yr (SF-measured properties) or $/unit (units, rooms, pads) for revenue, NOI and value, plus a
    check that underwritten EGI - expenses = underwritten NOI (within $5 or 0.1%)."""
    size, uom = rec.get("units"), str(rec.get("unit_of_measure") or "").strip()
    out = {"size_basis": None, "uw_egi_per_sf": None, "most_recent_egi_per_sf": None, "uw_noi_per_sf": None,
           "appraised_value_per_sf": None, "uw_egi_per_unit": None, "uw_noi_per_unit": None, "checks": []}
    if size and size > 0:
        per = lambda v: round(v / size, 2) if v else None  # noqa: E731
        if SF_UNITS.match(uom):
            out.update(size_basis="SF", uw_egi_per_sf=per(rec.get("uw_egi")), most_recent_egi_per_sf=per(rec.get("most_recent_egi")),
                       uw_noi_per_sf=per(rec.get("uw_noi")), appraised_value_per_sf=per(rec.get("appraised_value")))
        elif uom:
            out.update(size_basis=uom, uw_egi_per_unit=per(rec.get("uw_egi")), uw_noi_per_unit=per(rec.get("uw_noi")))
    egi, exp, noi = rec.get("uw_egi"), rec.get("uw_expenses"), rec.get("uw_noi")
    if egi and exp is not None and noi:
        diff = egi - exp - noi
        if abs(diff) > max(5, 0.001 * abs(noi)):
            out["checks"].append(f"UW EGI - expenses differs from UW NOI by ${diff:,.0f}")
    return out
