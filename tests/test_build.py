"""Offline tests for the data build, using a fake ArcGIS server."""
import json
import pathlib

import pytest

from pipeline import build as b


class FakeResp:
    def __init__(self, payload, url="https://example.test"):
        self._p, self.url = payload, url

    def raise_for_status(self):
        pass

    def json(self):
        return self._p


class FakeSession:
    """Serves paged ArcGIS responses for the parcel and land-use layers."""

    def __init__(self, parcels, landuse, landuse_fails=False):
        self.parcels, self.landuse, self.landuse_fails = parcels, landuse, landuse_fails
        self.headers = {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, dict(params)))
        rows = self.parcels if url == b.PARCEL_LAYER else self.landuse
        if url == b.LANDUSE_LAYER and self.landuse_fails:
            return FakeResp({"error": {"code": 500, "message": "down"}})
        off, n = params["resultOffset"], params["resultRecordCount"]
        page = rows[off:off + n]
        return FakeResp({"features": page, "exceededTransferLimit": off + n < len(rows)})


def parcel_feature(apn, situs="1 MAIN ST", sf=1000.0, acreage=0.02, x=-119.8, y=34.4):
    return {"attributes": {"APN": apn, "Situs1": situs, "Situs2": "GOLETA, CA 93117",
                           "Acreage": acreage, "Shape__Area": sf},
            "centroid": {"x": x, "y": y}}


@pytest.fixture
def small_page(monkeypatch):
    monkeypatch.setattr(b, "PAGE_SIZE", 2)
    monkeypatch.setattr(b.time, "sleep", lambda s: None)


def test_fetch_all_pages_through_everything(small_page):
    rows = [parcel_feature(f"000-000-00{i}") for i in range(5)]
    s = FakeSession(rows, [])
    got = b.fetch_all(b.PARCEL_LAYER, {"where": "1=1"}, s)
    assert len(got) == 5
    assert [c[1]["resultOffset"] for c in s.calls] == [0, 2, 4]


def test_fetch_all_respects_limit(small_page):
    rows = [parcel_feature(f"000-000-00{i}") for i in range(5)]
    got = b.fetch_all(b.PARCEL_LAYER, {"where": "1=1"}, FakeSession(rows, []), limit=3)
    assert len(got) == 3


def test_build_writes_files_and_joins_land_use(tmp_path, small_page):
    parcels = [
        parcel_feature("071-220-016", "5320 OVERPASS RD", 45206.77, 1.14),
        parcel_feature("039-231-036", "1115 STATE ST", 14795.7, 0.03),
    ]
    landuse = [{"attributes": {"apn": "071-220-016", "landUse": "NURSERIES,GREENHOUSES"}}]
    result = b.build(tmp_path, session=FakeSession(parcels, landuse))

    data = json.loads((tmp_path / "parcels.json").read_text())
    by = {p["a"]: p for p in data}
    assert by["071-220-016"]["sf"] == 45207
    assert by["071-220-016"]["lu"] == "NURSERIES,GREENHOUSES"
    assert "lu" not in by["039-231-036"]
    meta = json.loads((tmp_path / "meta.json").read_text())
    assert meta["parcel_count"] == 2 and meta["warnings"] == []
    assert set(meta["field_key"]) >= {"a", "s", "c", "ac", "sf", "lu", "x", "y"}

    q = result["quality"]["fields"]
    assert q["situs1"]["matched"] == 1
    assert q["polygon_sqft"]["matched"] == 1
    assert q["land_use"]["matched"] == 1  # "NURSERIES,GREENHOUSES" == "Nurseries, Greenhouses" after normalizing
    # 1115 State St: 0.03 ac vs 14,796 SF polygon is a >10% gap
    assert result["quality"]["consistency"]["acreage_vs_polygon_gap_over_10pct"] == 1


def test_build_keeps_going_when_land_use_is_down(tmp_path, small_page):
    s = FakeSession([parcel_feature("071-220-016", "5320 OVERPASS RD", 45207, 1.14)], [], landuse_fails=True)
    result = b.build(tmp_path, session=s)
    assert result["meta"]["warnings"] and "Land use" in result["meta"]["warnings"][0]
    assert result["quality"]["fields"]["land_use"]["matched"] == 0


def test_build_refuses_empty_parcel_layer(tmp_path, small_page):
    with pytest.raises(RuntimeError, match="no parcels"):
        b.build(tmp_path, session=FakeSession([], []))


def test_quality_flags_polygon_mismatch(tmp_path):
    parcels = [{"a": "071-220-016", "s": "5320 OVERPASS RD", "c": "", "ac": 1.14, "sf": 40000,
                "lu": "NURSERIES,GREENHOUSES", "x": -119.8, "y": 34.4}]
    q = b.quality_report(parcels)["fields"]["polygon_sqft"]
    assert q["matched"] == 0 and q["mismatches"][0]["got"] == 40000


def test_gate_blocks_publish_on_golden_mismatch():
    good = [{"a": "071-220-016", "s": "5320 OVERPASS RD", "c": "", "ac": 1.14, "sf": 45207,
             "lu": "NURSERIES,GREENHOUSES", "x": -119.8, "y": 34.4}]
    bad = [dict(good[0], sf=30000)]
    # golden South Coast rows that are absent from a 1-parcel build fail "present_in_build"
    assert any("present_in_build" in r for r in b.gate_failures(b.quality_report(good)))
    assert any("polygon_sqft" in r for r in b.gate_failures(b.quality_report(bad)))


def test_gate_passes_when_all_golden_present_and_matching():
    import csv
    rows = [r for r in csv.DictReader(b.GOLDEN.open()) if r["gis_coverage"] == "south_coast"]
    parcels = []
    for r in rows:
        p = {"a": r["apn"], "s": r["expected_situs1"] or "X", "c": "", "ac": 1.0,
             "sf": int(r["expected_polygon_sqft"]) if r["expected_polygon_sqft"] else 1000,
             "lu": r["expected_use_description"].upper() or None, "x": -119.8, "y": 34.4}
        parcels.append(p)
    assert b.gate_failures(b.quality_report(parcels)) == []
