"""Offline tests for the ABS-EE (monthly CMBS) adapter."""
import json
import pathlib

from pipeline.sources import cmbs_abs as a

XML = (pathlib.Path(__file__).parent / "fixtures" / "absee_exh102_sample.xml").read_text()
REF = json.loads((pathlib.Path(__file__).parent / "reference" / "cmbs_monthly_reference.json").read_text())


def test_parse_exhibit_keeps_county_and_matches_filing():
    props = a.parse_exhibit(XML)
    assert [p["property_name"] for p in props] == ["Courtyard Marriott Goleta"]
    p = props[0]
    for k, v in REF["expected"].items():
        assert p[k] == v, k
    assert p["financials_months"] == 6 and p["reporting_period_end"] == "2026-11-12" and p["paid_through"] == "2026-11-06"


def test_pick_snapshots_yearly():
    f = [{"acc": str(i), "date": d} for i, d in enumerate(
        ["2026-11-25", "2026-10-26", "2025-11-24", "2025-06-25", "2024-11-25", "2023-11-27", "2023-07-25"])]
    assert [x["date"] for x in a.pick_snapshots(f)] == ["2026-11-25", "2025-11-24", "2024-11-25", "2023-11-27"]
    assert [x["date"] for x in a.pick_snapshots(f[:2])] == ["2026-11-25"]   # nothing near 12/24/36 months back
    assert a.pick_snapshots([]) == []


def test_matching_by_name_or_address():
    rec = {"property_name": "Courtyard Marriott Goleta", "address": "401 Storke Road", "city": "Goleta"}
    assert a.matches(rec, {"property_name": "COURTYARD MARRIOTT GOLETA", "address": "", "city": ""})
    assert a.matches(rec, {"property_name": "Courtyard Goleta", "address": "401 Storke Rd", "city": "Goleta"})
    assert not a.matches(rec, {"property_name": "Courtyard Goleta", "address": "401 Storke Rd", "city": "Santa Maria"})
    assert a.cik_of("https://www.sec.gov/Archives/edgar/data/1979859/000153949723001120/x.htm") == "1979859"


def test_in_county_city_fallback():
    from pipeline.sources import cmbs
    assert cmbs.in_county({"county": "", "city": "Lompoc", "state": "CA"})
    assert not cmbs.in_county({"county": "", "city": "Fresno", "state": "CA"})
    assert not cmbs.in_county({"county": "Ventura", "city": "Goleta", "state": "CA"})


def test_zero_financials_without_period_are_not_reported():
    xml = XML.replace("<mostRecentRevenueAmount>9899622.00000000</mostRecentRevenueAmount>", "<mostRecentRevenueAmount>.00000000</mostRecentRevenueAmount>") \
             .replace("<mostRecentNetOperatingIncomeAmount>4713923.12000000</mostRecentNetOperatingIncomeAmount>", "<mostRecentNetOperatingIncomeAmount>.00000000</mostRecentNetOperatingIncomeAmount>") \
             .replace("<mostRecentFinancialsStartDate>01-01-2026</mostRecentFinancialsStartDate><mostRecentFinancialsEndDate>06-30-2026</mostRecentFinancialsEndDate>", "")
    p = a.parse_exhibit(xml)[0]
    assert p["financials_reported"] is False and p["noi"] is None and p["revenue"] is None
    assert a.parse_exhibit(XML)[0]["financials_reported"] is True
