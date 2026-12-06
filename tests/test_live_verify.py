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


# County Recent Sales search: the hand-read reference sales must parse the same live, and the
# assessor detail page must show a transfer on or after each reference sale date.
import datetime as _dt  # noqa: E402
import json as _json  # noqa: E402
import pathlib as _pathlib  # noqa: E402

from pipeline.sources import sbc_sales  # noqa: E402

SALES_REF = _json.loads((_pathlib.Path(__file__).parent / "reference" / "sales_reference.json").read_text())["records"]


@pytest.fixture(scope="module")
def live_sales(http):
    out = {}
    for exp in SALES_REF:
        d = _dt.date.fromisoformat(exp["sale_date"])
        start = _dt.date(d.year, 1 if d.month <= 6 else 7, 1)
        end = _dt.date(d.year, 6, 30) if start.month == 1 else _dt.date(d.year, 12, 31)
        key = (start, min(end, _dt.date.today()))
        if key not in out:
            out[key] = [sbc_sales.normalize(r) for r in sbc_sales.fetch_window(http, *key)]
    return [r for rows in out.values() for r in rows]


@pytest.mark.parametrize("exp", SALES_REF, ids=[e["apn"] for e in SALES_REF])
def test_county_sale_matches_reference(exp, live_sales):
    got = next((r for r in live_sales if r["apn"] == exp["apn"] and r["sale_date"] == exp["sale_date"]), None)
    assert got is not None
    for k, v in exp.items():
        assert got[k] == v, k


@pytest.mark.parametrize("exp", SALES_REF, ids=[e["apn"] for e in SALES_REF])
def test_county_sale_agrees_with_assessor_transfer_date(exp, http):
    d = fetch_detail(exp["apn"], session=http)
    transfer = _dt.datetime.strptime(d["transfer_date"], "%m/%d/%Y").date()
    assert transfer >= _dt.date.fromisoformat(exp["sale_date"])


# Zillow Research: the county files still parse, and hand-read values agree within tolerance.
from pipeline.sources import zillow as _zillow  # noqa: E402

ZREF = _json.loads((_pathlib.Path(__file__).parent / "reference" / "zillow_reference.json").read_text())
ZREF_SMALL = [r for r in ZREF["records"] if r["geo"] in ("county", "metro")]  # skip the 100+ MB ZIP files


@pytest.mark.parametrize("exp", ZREF_SMALL, ids=[f"{r['dataset']}-{r['geo']}" for r in ZREF_SMALL])
def test_zillow_reference_within_tolerance(exp, http, tmp_path, monkeypatch):
    monkeypatch.setattr(_zillow, "CACHE", tmp_path)
    blob = _zillow.fetch_file(http, _zillow.DATASETS[exp["dataset"]]["files"][exp["geo"]], exp["geo"])
    row = next(r for r in blob["rows"] if r["RegionName"] == exp["region"])
    s = _zillow.summarize(row, _zillow.DATASETS[exp["dataset"]]["unit"])
    got = dict(s["series"]).get(exp["month"])
    assert got is not None
    assert abs(got - exp["value"]) <= ZREF["tolerance_pct"] / 100 * exp["value"]


# City of Santa Barbara zoning: hand-read reference parcels must match the live parcel master
# (zoning fields only; the layer also holds owner data, which is never requested).
from pipeline import build as _build  # noqa: E402
from pipeline.sources import city_zoning as _cz  # noqa: E402

ZONING_REF = _json.loads((_pathlib.Path(__file__).parent / "reference" / "zoning_reference.json").read_text())["records"]


@pytest.fixture(scope="module")
def live_zoning(http):
    return _cz.fetch(http, _build.fetch_all)


@pytest.mark.parametrize("exp", ZONING_REF, ids=[e["apn"] for e in ZONING_REF])
def test_city_zoning_matches_reference(exp, live_zoning):
    got = live_zoning["parcels"].get(exp["apn"], {})
    assert (got.get("z"), got.get("gp")) == (exp["z"], exp["gp"])
    assert all("owner" not in f.lower() and "mail" not in f.lower() for f in live_zoning["fields"])
