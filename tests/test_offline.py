"""Offline tests: run on every push, no network."""
import re

import pytest

from pipeline.sources.sb_county_parcels import normalize_apn

REQUIRED_COLUMNS = {
    "apn", "city", "property_type", "expected_situs1",
    "expected_polygon_sqft", "expected_flood_zone", "verified_on", "notes",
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


def test_verified_rows_have_expected_values(golden):
    for row in golden:
        if row["verified_on"]:
            assert row["expected_situs1"] and row["expected_polygon_sqft"], row["apn"]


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
