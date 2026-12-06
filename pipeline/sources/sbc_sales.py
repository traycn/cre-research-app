"""Santa Barbara County Assessor "Recent Sales" search: recorded sales with a transfer-tax price.

Source: https://sbcassessor.com/Assessor/SearchPropertySales.aspx (county Clerk-Recorder-Assessor).
Countywide, residential property uses only (no office, retail or industrial). For CRE the useful
uses are apartment buildings ("Residential 2-4 Units", "Residential 5 or More Units") and vacant
residential land. The county states: "Estimated Sale Price is derived from transfer tax." The
county documentary transfer tax is $0.55 per $500 of consideration less liens assumed, so the
estimate omits any loan the buyer assumed and is blank for exempt transfers (inheritance, gifts).

The page is an ASP.NET WebForm: GET it for the hidden state fields, POST a search (one 6-month
window at a time; the site's limit), then POST the grid's "Next" postback until the last page.
Windows that ended long enough ago are final and cached on disk so the nightly build only
re-reads recent ones.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import time
from html.parser import HTMLParser

SALES_URL = "https://sbcassessor.com/Assessor/SearchPropertySales.aspx"
DETAIL_URL = "https://sbcassessor.com/Assessor/details.aspx?apn="
TIMEOUT = 60
PAUSE_S = 0.5          # between requests: about 2 per second
MAX_PAGES = 400        # per window; a 6-month window is ~70 pages of 10 rows
FINAL_AFTER_DAYS = 120  # a window that ended this long ago is treated as final and cached
CACHE = pathlib.Path(os.environ.get("SALES_CACHE_DIR", ".cache/sales"))
PRICE_BASIS = "County estimate derived from documentary transfer tax ($0.55 per $500, less liens assumed)"

# County "Property Use" -> app property type. Only these are kept as comps.
INCOME_USES = {
    "Residential 2-4 Units": "multifamily",
    "Residential 5 or More Units": "multifamily",
    "Vacant Residential Land": "land",
}
ARMS_LENGTH_DOCS = {"DEED", "DEEDTT"}
COLUMNS = ["apn", "sale_date", "address", "est_sale_price", "bed_bath", "location", "year_built",
           "building_sf", "acreage", "property_use", "doc_type", "tra_prefix", "pct_reappraisable"]


class _Page(HTMLParser):
    """Hidden form fields, the gvSalesData rows, and the target of the pager's Next link."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden: dict[str, str] = {}
        self.header: list[str] = []
        self.rows: list[list[str]] = []
        self.next_target: str | None = None
        self._in_grid = 0
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._is_th = False
        self._depth_tables = 0
        self._link_href: str | None = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and a.get("type") == "hidden" and a.get("name"):
            self.hidden[a["name"]] = a.get("value") or ""
        if tag == "table":
            if a.get("id") == "gvSalesData":
                self._in_grid = 1
            elif self._in_grid:
                self._in_grid += 1
        if not self._in_grid:
            return
        if tag == "tr" and self._in_grid == 1:
            self._row = []
        elif tag in ("td", "th") and self._row is not None and self._in_grid == 1:
            self._cell, self._is_th = [], tag == "th"
        elif tag == "br" and self._cell is not None:
            self._cell.append(", ")
        elif tag == "a":
            self._link_href, self._link_text = a.get("href") or "", []

    def handle_endtag(self, tag):
        if not self._in_grid:
            return
        if tag == "a" and self._link_href is not None:
            if "Next" in "".join(self._link_text):
                m = re.search(r"__doPostBack\('([^']+)'", self._link_href)
                self.next_target = m.group(1) if m else None
            self._link_href = None
        elif tag in ("td", "th") and self._cell is not None and self._in_grid == 1:
            text = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            text = re.sub(r"\s*,\s*,", ",", text).replace(" ,", ",")
            self._row.append(text)
            self._cell = None
        elif tag == "tr" and self._row is not None and self._in_grid == 1:
            if self._is_th and len(self._row) > 5:
                self.header = self._row
            elif len(self._row) > 5:
                self.rows.append(self._row)
            self._row, self._is_th = None, False
        elif tag == "table":
            self._in_grid -= 1

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        if self._link_href is not None:
            self._link_text.append(data)


def parse_page(html: str) -> _Page:
    p = _Page()
    p.feed(html)
    return p


def _money(v: str) -> int | None:
    d = re.sub(r"[^\d]", "", v or "")
    return int(d) if d else None


def _num(v: str) -> float | None:
    try:
        return float(re.sub(r"[^\d.\-]", "", v)) if re.search(r"\d", v or "") else None
    except ValueError:
        return None


def normalize(row: list[str], header: list[str] | None = None) -> dict:
    """One grid row -> a sale record (raw strings kept alongside normalized values)."""
    if header and len(header) == len(COLUMNS):
        expected = ["APN", "Sale Date", "Address", "Est. Sale Price", "Bed / Bath", "Location", "Year Built",
                    "SQ. FT", "Acreage", "Property Use", "Doc Type", "TRA Prefix", "Percent Reappraisable"]
        if [h.strip() for h in header] != expected:
            raise ValueError(f"Sales grid columns changed: {header}")
    raw = dict(zip(COLUMNS, row))
    digits = re.sub(r"\D", "", raw["apn"])
    apn = f"{digits[:3]}-{digits[3:6]}-{digits[6:9]}" if len(digits) == 9 else raw["apn"].strip()
    try:
        sale_date = dt.datetime.strptime(raw["sale_date"].strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        sale_date = None
    street, _, cityline = raw["address"].partition(",")
    price = _money(raw["est_sale_price"])
    acreage = _num(raw["acreage"])
    sf = _num(raw["building_sf"])
    yb = _num(raw["year_built"])
    pct = _num(raw["pct_reappraisable"])
    use = raw["property_use"].strip()
    doc = raw["doc_type"].strip()
    land_sf = round(acreage * 43560) if acreage else None
    problems = []
    if price is None:
        problems.append("no transfer-tax price (exempt or non-sale transfer)")
    if doc not in ARMS_LENGTH_DOCS:
        problems.append(f"document type {doc or 'blank'} (not a grant deed)")
    if pct is not None and pct < 100:
        problems.append(f"partial interest ({pct:g}% reappraisable)")
    return {
        "apn": apn,
        "sale_date": sale_date,
        "address": street.strip(),
        "city_line": cityline.strip(),
        "est_sale_price": price,
        "price_basis": PRICE_BASIS,
        "property_use": use,
        "property_type": INCOME_USES.get(use, "other"),
        "location": raw["location"].strip(),
        "year_built": int(yb) if yb else None,
        "building_sf": int(sf) if sf else None,
        "acreage": acreage,
        "land_sf_from_acreage": land_sf,
        "price_per_land_sf": round(price / land_sf, 2) if price and land_sf else None,
        "price_per_building_sf": round(price / sf, 2) if price and sf else None,
        "bed_bath": raw["bed_bath"].strip() or None,
        "doc_type": doc,
        "tra_prefix": raw["tra_prefix"].strip(),
        "pct_reappraisable": pct,
        "arms_length": not problems,
        "problems": problems,
        "assessor_url": DETAIL_URL + digits,
        "raw": raw,
    }


def windows(today: dt.date, years: int) -> list[tuple[dt.date, dt.date]]:
    """Calendar half-years (Jan-Jun, Jul-Dec) covering the last `years` years, newest first."""
    out = []
    start = dt.date(today.year, 1 if today.month <= 6 else 7, 1)
    for _ in range(years * 2):
        end = dt.date(start.year, 6, 30) if start.month == 1 else dt.date(start.year, 12, 31)
        out.append((start, min(end, today)))
        start = dt.date(start.year, 1, 1) if start.month == 7 else dt.date(start.year - 1, 7, 1)
    return out


def _form(hidden: dict, start: dt.date, end: dt.date) -> dict:
    return {**hidden, "StartDateCalendar": start.isoformat(), "EndDateCalendar": end.isoformat(),
            "ddlLocation": "ALL", "ddlForeclosure": "Exclude TDEE"}


def fetch_window(session, start: dt.date, end: dt.date, pause: float = PAUSE_S) -> list[list[str]]:
    """All grid rows for one window (trustee's deeds excluded), following Next to the last page."""
    r = session.get(SALES_URL, timeout=TIMEOUT)
    r.raise_for_status()
    page = parse_page(r.text)
    if "__VIEWSTATE" not in page.hidden:
        raise RuntimeError("Sales search page has no ASP.NET form state; page layout changed")
    data = {**_form(page.hidden, start, end), "btnSearch": "Search"}
    rows: list[list[str]] = []
    seen: set[str] = set()
    header = None
    for _ in range(MAX_PAGES):
        time.sleep(pause)
        r = session.post(SALES_URL, data=data, timeout=TIMEOUT)
        r.raise_for_status()
        page = parse_page(r.text)
        header = header or page.header
        new = [row for row in page.rows if "|".join(row) not in seen]
        if page.rows and not new:
            raise RuntimeError(f"Sales pager stopped advancing at {len(rows)} rows ({start}..{end})")
        for row in new:
            seen.add("|".join(row))
            rows.append(row)
        if not page.next_target:
            break
        data = {**_form(page.hidden, start, end), "__EVENTTARGET": page.next_target, "__EVENTARGUMENT": ""}
    else:
        raise RuntimeError(f"Sales window {start}..{end} exceeded {MAX_PAGES} pages")
    if header and rows:
        normalize(rows[0], header)  # raises if the columns changed
    return rows


def collect(session, years: int | None = None, today: dt.date | None = None) -> dict:
    """Recorded income-property sales for the last `years` years (default 10, env SALES_YEARS)."""
    years = years or int(os.environ.get("SALES_YEARS", "10"))
    today = today or dt.date.today()
    CACHE.mkdir(parents=True, exist_ok=True)
    records, per_window, all_rows = [], [], 0
    for start, end in windows(today, years):
        path = CACHE / f"{start.isoformat()}_{end.isoformat()}.json"
        final = (today - end).days >= FINAL_AFTER_DAYS
        cached = final and path.exists()
        if cached:
            blob = json.loads(path.read_text(encoding="utf-8"))
        else:
            blob = {"retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                    "rows": fetch_window(session, start, end)}
            if final:
                path.write_text(json.dumps(blob), encoding="utf-8")
        kept = 0
        for row in blob["rows"]:
            rec = normalize(row)
            if rec["property_use"] in INCOME_USES:
                rec["retrieved_at"] = blob["retrieved_at"]
                rec["window"] = [start.isoformat(), end.isoformat()]
                records.append(rec)
                kept += 1
        all_rows += len(blob["rows"])
        per_window.append({"start": start.isoformat(), "end": end.isoformat(), "rows": len(blob["rows"]),
                           "income_rows": kept, "cached": cached, "retrieved_at": blob["retrieved_at"]})
    records.sort(key=lambda r: (r["sale_date"] or "", r["apn"]), reverse=True)
    return {"records": records, "windows": per_window, "rows_read": all_rows, "years": years,
            "source_url": SALES_URL, "price_basis": PRICE_BASIS}
