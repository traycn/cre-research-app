"""Offline tests for the county Recent Sales adapter (pipeline/sources/sbc_sales.py)."""
import datetime as dt
import json
import pathlib
import re

import pytest

from pipeline.sources import sbc_sales as s

FIX = pathlib.Path(__file__).parent / "fixtures"
PAGE1 = (FIX / "sbc_sales_page1.html").read_text(encoding="utf-8")
REF = json.loads((pathlib.Path(__file__).parent / "reference" / "sales_reference.json").read_text())

# Real rows read from the county search on 2026-12-05 (apartments and an exempt transfer).
LAST_ROWS = [
    ("003463007", "06/12/2026", "160 ASH AVE", "CARPINTERIA, CA 93013", "$4,850,000", "", "City of Carpinteria", "", "", "0.17", "Residential 5 or More Units", "DEED", "05", "100.00%"),
    ("079551016", "07/21/2026", "406 ELLWOOD BEACH DR", "GOLETA, CA 93117", "$3,235,000", "", "City of Goleta", "", "", "0.26", "Residential 5 or More Units", "DEED", "08", "100.00%"),
    ("037032008", "10/16/2026", "823 BATH ST", "SANTA BARBARA, CA 93101", "", "", "City of Santa Barbara", "", "", "0.33", "Residential 5 or More Units", "DIE", "02", "100.00%"),
    ("017052001", "10/26/2026", "1002 MONTECITO ST", "SANTA BARBARA, CA 93103", "", "", "City of Santa Barbara", "", "", "0.12", "Residential 2-4 Units", "DEED", "02", "100.00%"),
]


def last_page(rows=LAST_ROWS):
    """PAGE1 with its data rows replaced and no Next link (a final page)."""
    def tr(r):
        apn = f"{r[0][:3]}-{r[0][3:6]}-{r[0][6:]}"
        cells = [f'<a href="details.aspx?apn={r[0]}">{apn} </a>', r[1], f"{r[2]},<br>{r[3]}", *r[4:]]
        return '<tr class="sales-grid-row">' + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    head_end = PAGE1.index("</tr>", PAGE1.index('id="gvSalesData"')) + len("</tr>")
    pager = PAGE1.index('<tr><td colspan="13">')
    html = PAGE1[:head_end] + "".join(tr(r) for r in rows) + PAGE1[pager:]
    return re.sub(r'<a id="gvSalesData_ctl13_LinkButton3"[^>]*>Next ›</a>', "", html)


def test_parse_page_reads_state_header_rows_and_next():
    p = s.parse_page(PAGE1)
    assert {"__VIEWSTATE", "__EVENTVALIDATION", "__VIEWSTATEGENERATOR"} <= set(p.hidden)
    assert p.header[3] == "Est. Sale Price" and len(p.header) == 13
    assert len(p.rows) == 10
    assert p.next_target == "gvSalesData$ctl13$LinkButton3"
    assert s.parse_page(last_page()).next_target is None


def test_normalize_apartment_row():
    p = s.parse_page(PAGE1)
    row = next(r for r in p.rows if r[0].startswith("003-305-003"))
    rec = s.normalize(row, p.header)
    assert rec["apn"] == "003-305-003" and rec["sale_date"] == "2026-06-09"
    assert rec["address"] == "4837 SEVENTH ST" and rec["city_line"] == "CARPINTERIA, CA 93013"
    assert rec["est_sale_price"] == 1900000 and rec["property_type"] == "multifamily"
    assert rec["building_sf"] is None and rec["year_built"] is None  # county shows 0 / blank
    assert rec["land_sf_from_acreage"] == round(0.17 * 43560)
    assert rec["price_per_land_sf"] == round(1900000 / round(0.17 * 43560), 2)
    assert rec["arms_length"] and rec["problems"] == []
    assert rec["raw"]["est_sale_price"] == "$1,900,000"
    assert rec["assessor_url"].endswith("003305003")


def test_normalize_flags_non_sales():
    p = s.parse_page(last_page())
    by = {r[0][:11]: s.normalize(r) for r in p.rows}
    die = by["037-032-008"]
    assert not die["arms_length"] and die["est_sale_price"] is None
    assert any("no transfer-tax price" in x for x in die["problems"]) and any("DIE" in x for x in die["problems"])
    partial = s.normalize(["001-000-001", "01/02/2026", "1 A ST,<br>X", "$500,000", "", "", "", "", "0.1",
                           "Residential 2-4 Units", "DEED", "01", "50.00%"])
    assert partial["problems"] == ["partial interest (50% reappraisable)"]


def test_column_change_is_detected():
    p = s.parse_page(PAGE1)
    hdr = list(p.header)
    hdr[3] = "Sale Price"
    with pytest.raises(ValueError):
        s.normalize(p.rows[0], hdr)


def test_windows_are_half_years_newest_first():
    w = s.windows(dt.date(2026, 12, 5), 2)
    assert w == [(dt.date(2026, 7, 1), dt.date(2026, 12, 5)), (dt.date(2026, 1, 1), dt.date(2026, 6, 30)),
                 (dt.date(2025, 7, 1), dt.date(2025, 12, 31)), (dt.date(2025, 1, 1), dt.date(2025, 6, 30))]
    assert all((e - st).days < 184 for st, e in w)


class Resp:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


class SalesSession:
    """GET returns the search form; POSTs return page 1, then the last page."""

    def __init__(self):
        self.posts = []
        self.headers = {}

    def get(self, url, timeout=None, **kw):
        assert url == s.SALES_URL
        return Resp(PAGE1)

    def post(self, url, data=None, timeout=None, **kw):
        self.posts.append(dict(data))
        return Resp(PAGE1 if len(self.posts) == 1 else last_page())


def test_fetch_window_follows_postbacks(monkeypatch):
    monkeypatch.setattr(s.time, "sleep", lambda x: None)
    sess = SalesSession()
    rows = s.fetch_window(sess, dt.date(2026, 7, 1), dt.date(2026, 12, 5))
    assert len(rows) == 14
    first, second = sess.posts
    assert first["btnSearch"] == "Search" and first["StartDateCalendar"] == "2026-07-01"
    assert first["ddlForeclosure"] == "Exclude TDEE" and "__VIEWSTATE" in first
    assert second["__EVENTTARGET"] == "gvSalesData$ctl13$LinkButton3" and "btnSearch" not in second


def test_fetch_window_stops_if_pager_repeats(monkeypatch):
    monkeypatch.setattr(s.time, "sleep", lambda x: None)
    sess = SalesSession()
    sess.post = lambda url, data=None, timeout=None, **kw: Resp(PAGE1)
    with pytest.raises(RuntimeError, match="stopped advancing"):
        s.fetch_window(sess, dt.date(2026, 7, 1), dt.date(2026, 12, 5))


def test_collect_keeps_income_uses_and_caches_final_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "CACHE", tmp_path)
    monkeypatch.setattr(s.time, "sleep", lambda x: None)
    calls = []

    def fake_window(session, start, end, pause=0):
        calls.append(start)
        p1, p2 = s.parse_page(PAGE1), s.parse_page(last_page())
        return p1.rows + p2.rows

    monkeypatch.setattr(s, "fetch_window", fake_window)
    out = s.collect(None, years=1, today=dt.date(2026, 12, 5))
    assert [w["start"] for w in out["windows"]] == ["2026-07-01", "2026-01-01"]
    assert all(r["property_use"] in s.INCOME_USES for r in out["records"])
    assert len(out["records"]) == 2 * 5  # per window: 1 two-to-four on page 1 + 4 on the last page
    assert out["rows_read"] == 28
    # Jan-Jun 2026 ended >120 days before Dec 5 -> final and cached; Jul-Dec is still open.
    assert (tmp_path / "2026-01-01_2026-06-30.json").exists()
    assert not (tmp_path / "2026-07-01_2026-12-05.json").exists()
    calls.clear()
    out2 = s.collect(None, years=1, today=dt.date(2026, 12, 5))
    assert calls == [dt.date(2026, 7, 1)] and out2["windows"][1]["cached"] is True


def test_reference_rows_parse_to_hand_read_values():
    recs = {r["apn"]: r for r in (s.normalize(x) for x in s.parse_page(last_page()).rows)}
    for exp in REF["records"]:
        got = recs[exp["apn"]]
        for k, v in exp.items():
            assert got[k] == v, (exp["apn"], k)
