"""Live verification against primary sources. Run with: pytest -m live

Checks every golden parcel that has hand-verified expected values. Parcels
without expected values are only checked to see whether the county layer finds them.
"""
import pytest
import requests

from pipeline.sources.fema_nfhl import flood_zone
from pipeline.sources.sb_county_parcels import fetch_parcel
from tests.conftest import load_golden

LOT_TOLERANCE = 0.02  # +/- 2%
ROWS = load_golden()
VERIFIED = [r for r in ROWS if r["verified_on"]]

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def http():
    s = requests.Session()
    s.headers["User-Agent"] = "cre-research-app verification (GitHub Actions)"
    return s


@pytest.mark.parametrize("row", VERIFIED, ids=[r["apn"] for r in VERIFIED])
def test_parcel_matches_golden(row, http):
    p = fetch_parcel(row["apn"], session=http)
    assert p["situs1"] == row["expected_situs1"]
    expected = int(row["expected_polygon_sqft"])
    assert abs(p["polygon_sqft"] - expected) / expected <= LOT_TOLERANCE, (
        f"polygon {p['polygon_sqft']} vs expected {expected}"
    )


@pytest.mark.parametrize("row", VERIFIED, ids=[r["apn"] for r in VERIFIED])
def test_flood_zone_matches_golden(row, http):
    if not row["expected_flood_zone"]:
        pytest.skip("no expected flood zone")
    p = fetch_parcel(row["apn"], session=http)
    fz = flood_zone(p["centroid_lon"], p["centroid_lat"], session=http)
    assert fz["fld_zone"] == row["expected_flood_zone"]


@pytest.mark.parametrize("row", ROWS, ids=[r["apn"] for r in ROWS])
def test_parcel_exists_in_county_layer(row, http):
    p = fetch_parcel(row["apn"], session=http)
    assert p["polygon_sqft"] and p["polygon_sqft"] > 0
