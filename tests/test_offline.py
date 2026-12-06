"""Offline tests: run on every push, no network."""
import pathlib
import re

import pytest

from pipeline.sources.sb_county_parcels import normalize_apn
from pipeline.sources.sbc_assessor_detail import parse_detail_html

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
REQUIRED_COLUMNS = {
    "apn", "city", "property_type", "gis_coverage", "expected_situs1",
    "expected_polygon_sqft", "expected_flood_zone", "expected_use_description",
    "expected_jurisdiction", "expected_acreage", "expected_tract_2010", "expected_tract_2020", "verified_on", "notes",
}


def test_golden_has_required_columns(golden):
    assert golden, "golden_parcels.csv is empty"
    assert REQUIRED_COLUMNS <= set(golden[0].keys())


def test_golden_has_at_least_20_parcels(golden):
    assert len(golden) >= 20


def test_golden_apns_are_well_formed_and_unique(golden):
    apns = [row["apn"] for row in golden]
    for apn in apns:
        assert re.fullmatch(r"\d{3}-\d{3}-\d{3}", apn), f"Malformed APN: {apn}"
    assert len(apns) == len(set(apns)), "Duplicate APNs in golden set"


def test_gis_coverage_values(golden):
    for row in golden:
        assert row["gis_coverage"] in {"south_coast", "detail_only"}, row["apn"]


def test_verified_rows_have_expected_values(golden):
    for row in golden:
        if not row["verified_on"]:
            continue
        assert row["expected_situs1"] and row["expected_acreage"], row["apn"]
        if row["gis_coverage"] == "south_coast":
            assert row["expected_polygon_sqft"], row["apn"]


@pytest.mark.parametrize("raw,expected", [
    ("071-220-016", "071-220-016"),
    ("071220016", "071-220-016"),
    (" 071 220 016 ", "071-220-016"),
])
def test_normalize_apn(raw, expected):
    assert normalize_apn(raw) == expected


@pytest.mark.parametrize("bad", ["001-420-CA", "12345", ""])
def test_normalize_apn_rejects_malformed(bad):
    with pytest.raises(ValueError):
        normalize_apn(bad)


def test_parse_assessor_detail_fixture():
    html = (FIXTURES / "assessor_detail_125101014.html").read_text(encoding="utf-8")
    d = parse_detail_html(html)
    assert d["apn"] == "125-101-014"
    assert d["situs1"] == "523 S MCCLELLAND ST"
    assert d["situs2"] == "SANTA MARIA, CA 93454"
    assert d["use_description"] == "Office Buildings (1 Story)"
    assert d["jurisdiction"] == "City of Santa Maria"
    assert d["assessor_acreage"] == 1.05
    assert d["transfer_date"] == "03/01/1975"
    assert d["net_assessed_value"] == 0
    assert d["homeowner_exemption"] == 0
