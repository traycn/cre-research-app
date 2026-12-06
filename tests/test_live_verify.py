"""Live verification against primary sources. Run with: pytest -m live

- The county GIS parcel layer covers the South Coast only (Gaviota to
  Montecito). Polygon and flood checks run on `gis_coverage=south_coast` rows.
- The assessor detail page covers the whole county. Use, jurisdiction and
  acreage checks run on every verified row; the existence check uses it for
  `detail_only` rows.
"""
import time

import pytest
import requests

from pipeline.sources.fema_nfhl import flood_zone
from pipeline.sources.sb_county_parcels import fetch_parcel
from pipeline.sources.sbc_assessor_detail import fetch_detail
from tests.conftest import load_golden

LOT_TOLERANCE = 0.02  # +/- 2%
ROWS = load_golden()
VERIFIED = [r for r in ROWS if r["verified_on"]]
VERIFIED_GIS = [r for r in VERIFIED if r["gis_coverage"] == "south_coast"]

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def http():
    s = requests.Session()
    s.headers["User-Agent"] = "cre-research-app verification (GitHub Actions; github.com/traycn/cre-research-app)"
    return s


@pytest.fixture(autouse=True)
def polite_pause():
    yield
    time.sleep(0.5)  # keep request volume low on county servers


def _ids(rows):
    return [r["apn"] for r in rows]


@pytest.mark.parametrize("row", VERIFIED_GIS, ids=_ids(VERIFIED_GIS))
def test_gis_parcel_matches_golden(row, http):
    p = fetch_parcel(row["apn"], session=http)
    assert p["situs1"] == row["expected_situs1"]
    expected = int(row["expected_polygon_sqft"])
    assert abs(p["polygon_sqft"] - expected) / expected <= LOT_TOLERANCE, (
        f"polygon {p['polygon_sqft']} vs expected {expected}"
    )


@pytest.mark.parametrize("row", VERIFIED_GIS, ids=_ids(VERIFIED_GIS))
def test_flood_zone_matches_golden(row, http):
    if not row["expected_flood_zone"]:
        pytest.skip("no expected flood zone")
    p = fetch_parcel(row["apn"], session=http)
    fz = flood_zone(p["centroid_lon"], p["centroid_lat"], session=http)
    assert fz["fld_zone"] == row["expected_flood_zone"]


@pytest.mark.parametrize("row", VERIFIED, ids=_ids(VERIFIED))
def test_assessor_detail_matches_golden(row, http):
    d = fetch_detail(row["apn"], session=http)
    assert d["situs1"] == row["expected_situs1"]
    assert d["use_description"] == row["expected_use_description"]
    assert d["jurisdiction"] == row["expected_jurisdiction"]
    assert d["assessor_acreage"] == float(row["expected_acreage"])


@pytest.mark.parametrize("row", ROWS, ids=_ids(ROWS))
def test_parcel_exists_in_county_sources(row, http):
    if row["gis_coverage"] == "south_coast":
        p = fetch_parcel(row["apn"], session=http)
        assert p["polygon_sqft"] and p["polygon_sqft"] > 0
    else:
        d = fetch_detail(row["apn"], session=http)
        assert d["apn"] == row["apn"]
