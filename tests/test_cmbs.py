"""CMBS annex parsing (offline, fixture shaped like an EDGAR Annex A-1)."""
import pathlib

import pytest

from pipeline.sources import cmbs

HTML = (pathlib.Path(__file__).parent / "fixtures" / "cmbs_annex_sample.html").read_text()
FILING = {"url": "https://www.sec.gov/Archives/edgar/data/1979859/000153949723001120/n3646_x5-annexa1.htm",
          "form": "FWP", "date": "2023-06-20", "deal": "Benchmark 2023-B39 Mortgage Trust"}


def test_stitches_split_tables_and_filters_county():
    recs = [r for r in cmbs.parse_annex(HTML) if cmbs.in_county(r)]
    names = [r["property_name"] for r in recs]
    assert names == ["Courtyard Marriott Goleta", "Super Storage"]      # Fresno excluded


def test_courtyard_matches_filing_values():
    rec = next(r for r in cmbs.parse_annex(HTML) if r["property_name"] == "Courtyard Marriott Goleta")
    out = cmbs.finalize(rec, FILING)
    assert (out["address"], out["city"], out["year_built"], out["units"]) == ("401 Storke Road", "Goleta", "2012", 115)
    assert (out["uw_noi"], out["appraised_value"], out["most_recent_noi"]) == (4981435, 52500000, 5033099)
    assert out["uw_noi_to_appraised_value_pct"] == 9.49
    assert out["purchase_price"] == 0 and out["uw_noi_to_purchase_price_pct"] is None
    assert out["occupancy_pct"] == 88.1 and out["in_qoz"] == "No" and out["missing"] == []
    assert out["deal"].startswith("Benchmark") and out["source_url"] == FILING["url"]


def test_older_header_variants():
    rec = next(r for r in cmbs.parse_annex(HTML) if r["property_name"] == "Super Storage")
    out = cmbs.finalize(rec, FILING)
    assert (out["occupancy_pct"], out["appraised_value"], out["uw_noi"], out["appraisal_date"]) == (91.7, 5900000, 302898, "8/28/2019")
    assert "year_built" in out["missing"]


@pytest.mark.parametrize("h,key", [
    ("Underwritten Net Operating Income ($)", "uw_noi"), ("Occupancy Rate(2)", "occupancy_pct"),
    ("Appraised Value As-of Date", "appraisal_date"), ("Property Located Within a Qualified Opportunity Zone (Y/N)", "in_qoz"),
    ("Uses: Purchase Price ($)", "purchase_price"), ("Loan / Property Flag", None)])
def test_header_mapping(h, key):
    assert cmbs.canonical(h) == key


@pytest.mark.parametrize("addr,key", [
    ("401 Storke Road", "401 STORKE RD"), ("5665 Hollister Avenue", "5665 HOLLISTER AVE"),
    ("1318-1482 South Broadway", "1318 S BROADWAY"), ("249 and 301 Verano Drive", "249 VERANO DR"),
    ("808, 812-814 State Street; 813-819 Anacapa Street", "808 STATE ST"), ("NAP", None)])
def test_address_key(addr, key):
    assert cmbs.address_key(addr) == key


@pytest.mark.parametrize("v,n", [("$5,900,000", 5900000), ("88.1%", 88.1), ("NAP", None), ("NAV", None), ("", None)])
def test_numbers(v, n):
    assert cmbs.to_number(v) == n


def test_dedupe_merges_pari_passu_repeats_only():
    base = {"property_name": "Santa Maria - Skyway Dr", "address": "1650 East Skyway Drive", "city": "Santa Maria",
            "uw_noi": 780912, "appraised_value": 14160000}
    a = {**base, "deal": "BMARK 2021-B25", "filed": "2021-03-10", "source_url": "u1", "missing": ["units"]}
    b = {**base, "deal": "BMARK 2021-B26", "filed": "2021-05-20", "source_url": "u2", "missing": []}
    refi = {**base, "uw_noi": 900000, "appraised_value": 17000000, "deal": "X 2025", "filed": "2025-01-01", "source_url": "u3", "missing": []}
    other = {"property_name": "Carrillo Plaza", "address": "202-210 West Carrillo Street", "city": "Santa Barbara",
             "uw_noi": 599459, "appraised_value": 11000000, "deal": "BBCMS", "filed": "2025-02-18", "source_url": "u4", "missing": []}
    out = cmbs.dedupe([a, b, refi, other])
    assert len(out) == 3
    sky = next(r for r in out if r["uw_noi"] == 780912)
    assert sky["source_url"] == "u2" and sky["also_in"] == [{"deal": "BMARK 2021-B25", "filed": "2021-03-10", "source_url": "u1"}]
    assert next(r for r in out if r["uw_noi"] == 900000)["also_in"] == []


def test_record_id_is_stable():
    r = {"source_url": "https://www.sec.gov/x.htm", "property_name": "Carrillo Plaza"}
    assert cmbs.record_id(r) == cmbs.record_id(dict(r)) and cmbs.record_id(r).startswith("cmbs-")
    assert cmbs.record_id(r) != cmbs.record_id({**r, "property_name": "El Paseo"})


def test_courtyard_revenue_and_per_room():
    rec = next(r for r in cmbs.parse_annex(HTML) if r["property_name"] == "Courtyard Marriott Goleta")
    out = cmbs.finalize(rec, FILING)
    # "Second Most Recent EGI" must not be read as Most Recent EGI.
    assert (out["uw_egi"], out["uw_expenses"], out["most_recent_egi"]) == (11052781, 6071345, 11052781)
    assert out["size_basis"] == "Rooms" and out["uw_egi_per_sf"] is None
    assert out["uw_egi_per_unit"] == round(11052781 / 115, 2) and out["uw_noi_per_unit"] == round(4981435 / 115, 2)
    assert out["checks"] == []  # 11,052,781 - 6,071,345 = 4,981,436 vs UW NOI 4,981,435


def test_per_sf_for_square_foot_properties_and_egi_check():
    rec = {"units": 18736, "unit_of_measure": "SF", "uw_egi": 1100000, "uw_expenses": 500541, "uw_noi": 599459,
           "most_recent_egi": 1150000, "appraised_value": 11000000}
    out = cmbs.per_size(rec)
    assert out["size_basis"] == "SF"
    assert out["uw_egi_per_sf"] == round(1100000 / 18736, 2) and out["uw_noi_per_sf"] == round(599459 / 18736, 2)
    assert out["appraised_value_per_sf"] == round(11000000 / 18736, 2) and out["most_recent_egi_per_sf"] == round(1150000 / 18736, 2)
    assert out["checks"] == []
    bad = cmbs.per_size({**rec, "uw_expenses": 400000})
    assert bad["checks"] and "differs from UW NOI" in bad["checks"][0]
    assert cmbs.per_size({**rec, "unit_of_measure": "Square Feet"})["size_basis"] == "SF"
    assert cmbs.per_size({**rec, "units": None})["uw_egi_per_sf"] is None


@pytest.mark.parametrize("header,key", [("Underwritten EGI ($)", "uw_egi"), ("UW Revenues ($)", "uw_egi"),
                                         ("Underwritten Expenses ($)", "uw_expenses"), ("Most Recent EGI ($)", "most_recent_egi"),
                                         ("Most Recent Revenues ($)", "most_recent_egi")])
def test_revenue_header_variants(header, key):
    assert cmbs.canonical(cmbs.norm_header(header)) == key


def test_second_most_recent_egi_is_not_mapped():
    assert cmbs.canonical(cmbs.norm_header("Second Most Recent EGI ($)")) is None
