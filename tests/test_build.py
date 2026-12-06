"""Offline tests for the data build, using a fake ArcGIS server."""
import json
import pathlib

import pytest

from pipeline import build as b
from pipeline.sources import acs, census_tracts, city_zoning, cmbs, geocode, gsa_leases, qoz, sbc_sales, zillow
from tests.test_zillow import ZSession
from tests.test_sales import PAGE1 as SALES_PAGE1, last_page as sales_last_page

REF = json.loads(b.QOZ_REFERENCE.read_text())
CMBS_HTML = (pathlib.Path(__file__).parent / "fixtures" / "cmbs_annex_sample.html").read_text()
ABSEE_XML = (pathlib.Path(__file__).parent / "fixtures" / "absee_exh102_sample.xml").read_text()


def make_xlsx(tracts, as_numbers=False):
    """A minimal workbook shaped like the CDFI list: header row, then one tract per row."""
    import io
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["State", "County", "Census Tract Number", "Tract Type"])
    ws.append(["Alabama", "Autauga", 1001020700 if as_numbers else "01001020700", "Low-Income Community"])
    for tr in tracts:
        ws.append(["California", "Santa Barbara", int(tr) if as_numbers else tr, "Low-Income Community"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


SQUARE = [[[-120.3, 34.3], [-119.5, 34.3], [-119.5, 34.6], [-120.3, 34.6], [-120.3, 34.3]]]


class FakeResp:
    def __init__(self, payload=None, url="https://example.test", content=b"", status=200):
        self._p, self.url, self.content, self.status_code = payload, url, content, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise b.requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._p


class FakeSession:
    """Serves paged ArcGIS responses for the parcel and land-use layers."""

    def __init__(self, parcels, landuse, landuse_fails=False):
        self.parcels, self.landuse, self.landuse_fails = parcels, landuse, landuse_fails
        self.issues = []
        self.cmbs_on = False
        self.sales_fail = False
        self.zillow_fail = False
        self.geocode_miss_all = False
        self.zoning_fail = set()   # layer URLs that error
        self.zoning = [
            {"attributes": {"APN": "039-231-036", "zone": "C-G", "luDesignations": "Commercial-High Density Residential", "czJurisdiction": "-", "majorTransit": "Yes"}},
            {"attributes": {"APN": "039-051-022", "zone": "R-MH", "luDesignations": "Medium High Density Residential", "czJurisdiction": "Yes"}},
        ]
        self.aud = [{"attributes": {"APN": "039-051-022", "Zone": "R-MH"}}, {"attributes": {"APN": "039-231-036", "Zone": "C-2"}}]
        self._z = ZSession()
        self.headers = {}
        self.calls = []

    def post(self, url, data=None, timeout=None, files=None, **kw):
        self.calls.append((url, {"post": True}))
        if url == geocode.BATCH_URL:
            # Every address lands inside the fake tract square, except the hand-checked reference addresses.
            import csv as _csv, io as _io
            refs = {r["address"] for r in json.loads(b.GEOCODE_REFERENCE.read_text())["records"]}
            out = []
            for row in _csv.reader(_io.StringIO(files["addressFile"][1])):
                k = geocode.key(*row[1:5])
                out.append(f'"{row[0]}","{k}","No_Match"' if k in refs or self.geocode_miss_all else
                           f'"{row[0]}","{k}","Match","Exact","{k}","-119.8,34.45","1","L"')
            r = FakeResp(None, url); r.text = "\n".join(out); return r
        r = FakeResp(None, url); r.text = sales_last_page(); return r

    def head(self, url, **kw):
        if self.zillow_fail:
            return FakeResp(None, url, status=403)
        return self._z.head(url, **kw)

    def get(self, url, params=None, timeout=None, headers=None, stream=False):
        self.calls.append((url, dict(params or {})))
        if url.startswith(zillow.BASE):
            return self._z.get(url, stream=stream)
        for layer in city_zoning.LAYERS + [city_zoning.AUD_LAYER]:
            if url in (layer, layer + "/query"):
                if layer in self.zoning_fail:
                    return FakeResp({"error": {"code": 500, "message": "down"}}, url)
                if url == layer:
                    names = ["OBJECTID", "APN", "zone", "luDesignations", "czJurisdiction", "majorTransit", "ownerName", "mailingAddress1"]
                    return FakeResp({"fields": [{"name": n} for n in names]}, url)
                assert "owner" not in params.get("outFields", "").lower() and params.get("outFields") != "*"
                rows = self.aud if layer == city_zoning.AUD_LAYER else self.zoning
                off, n = params["resultOffset"], params["resultRecordCount"]
                return FakeResp({"features": rows[off:off + n], "exceededTransferLimit": off + n < len(rows)}, url)
        if url == sbc_sales.SALES_URL:
            if self.sales_fail:
                return FakeResp(None, url, status=503)
            r = FakeResp(None, url); r.text = SALES_PAGE1; return r
        if url in census_tracts.TIGER_LAYERS.values():
            return FakeResp({"features": [{"attributes": {"GEOID": "06083003001"}, "geometry": {"rings": SQUARE}}]}, url)
        for key, spec in qoz.LISTS.items():
            if url == spec["url"]:
                return FakeResp(url=url, content=make_xlsx(REF[key]["tracts"], as_numbers=(key == "2018")))
        if url == cmbs.FTS:
            hits = [{"_id": "0001539497-23-001120:n3646_x5-annexa1.htm",
                     "_source": {"ciks": ["0001979859"], "form": "FWP", "file_date": "2023-06-20",
                                 "display_names": ["Benchmark 2023-B39 Mortgage Trust  (CIK 0001979859)"]}}] if self.cmbs_on else []
            return FakeResp({"hits": {"total": {"value": len(hits)}, "hits": hits}}, url)
        if url == gsa_leases.DATASET_PAGE:
            r = FakeResp(None, url)
            r.text = ('<a href="https://inventory.data.gov/d/r/a/download/2026-5-15-iolp-leases.xlsx">old</a>'
                      '<a href="https://inventory.data.gov/d/r/b/download/2026-12-4-iolp-leases.xlsx">new</a>'
                      '<a href="https://inventory.data.gov/d/r/c/download/2026-12-4-iolp-buildings.xlsx">bldg</a>')
            return r
        if url == "https://inventory.data.gov/d/r/b/download/2026-12-4-iolp-leases.xlsx":
            url = "https://example.test/iolp-leases.xlsx"
        if url == "https://example.test/iolp-leases.xlsx":
            import io as _io
            from openpyxl import Workbook
            wb = Workbook(); ws = wb.active
            ws.append(["Location Code", "Real Property Asset Name", "Street Address", "City", "State", "Zip Code", "Building Rentable Square Feet",
                       "Available Square Feet", "Lease Number", "Lease Effective Date", "Lease Expiration Date"])
            ws.append(["CA1234", "FEDERAL OFFICE", "5320 OVERPASS RD", "GOLETA", "CA", "93111", 12000, 0, "LCA01234", "2021-03-01", "2031-02-28"])
            ws.append(["CA9999", "OTHER", "1 MAIN ST", "FRESNO", "CA", "93721", 5000, 0, "LCA09999", "2020-01-01", "2030-01-01"])
            buf = _io.BytesIO(); wb.save(buf)
            return FakeResp(None, url, content=buf.getvalue())
        if url.startswith("https://data.sec.gov/submissions/CIK"):
            return FakeResp({"filings": {"recent": {"accessionNumber": ["0001888524-26-021024", "0001888524-25-000001"],
                                                    "filingDate": ["2026-11-25", "2025-11-25"], "form": ["ABS-EE", "ABS-EE"]}}}, url)
        if url.endswith("/index.json"):
            return FakeResp({"directory": {"item": [{"name": "abs.htm"}, {"name": "exh_102.xml"}]}}, url)
        if url.endswith("exh_102.xml"):
            r = FakeResp(None, url); r.text = ABSEE_XML; return r
        if url.startswith("https://www.sec.gov/Archives/"):
            r = FakeResp(None, url); r.text = CMBS_HTML; return r
        if url.startswith("https://api.github.com/repos/"):
            return FakeResp(self.issues, url)
        if url.startswith("https://api.census.gov/data/2025"):
            return FakeResp(None, url, status=404)
        if url.startswith("https://api.census.gov/data/"):
            hdr = ["NAME"] + list(acs.VARIABLES)
            vals = ["3000", "85000", "36.5", "1200", "60", "1140", "570", "1600", "64"]
            if params.get("for", "").startswith("tract"):
                return FakeResp([hdr + ["state", "county", "tract"], ["Tract 30.01"] + vals + ["06", "083", "003001"],
                                 ["Tract 9800"] + ["0", "-666666666", "-666666666", "0", "0", "0", "0", "0", "0"] + ["06", "083", "980000"]], url)
            return FakeResp([hdr + ["state", "county"], ["Santa Barbara County"] + ["3000", "92000", "34.0", "1300", "70", "1230", "600", "1700", "70"] + ["06", "083"]], url)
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


@pytest.fixture(autouse=True)
def sales_cache(tmp_path_factory, monkeypatch):
    monkeypatch.setattr(sbc_sales, "CACHE", tmp_path_factory.mktemp("sales-cache"))
    monkeypatch.setattr(zillow, "CACHE", tmp_path_factory.mktemp("zillow-cache"))
    monkeypatch.setattr(geocode, "CACHE", tmp_path_factory.mktemp("geocode") / "geocode.json")
    monkeypatch.setenv("SALES_YEARS", "1")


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


def test_build_writes_files_and_joins_land_use(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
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
    q = json.loads((tmp_path / "quality.json").read_text())
    assert q["gated"] == list(b.GATED_FIELDS) and "land_use" not in q["gated"]
    assert set(meta["field_key"]) >= {"a", "s", "c", "ac", "sf", "lu", "x", "y"}

    assert by["071-220-016"]["t10"] == "003001" and by["071-220-016"]["t20"] == "003001"
    assert meta["oz"]["2027"]["tracts"] == [x[5:] for x in REF["2027"]["tracts"]]
    assert meta["oz"]["2027"]["period"] == "2027-01-01 through 2036-12-31"
    assert set(meta["tracts"]) == {"2010", "2020"}
    assert meta["acs"]["year"] == 2024 and meta["acs"]["survey"] == "ACS 5-year 2020-2024"
    assert "test-key" not in json.dumps(meta)              # the key never reaches outputs
    t = meta["acs"]["tracts"]["003001"]
    assert (t["population"], t["median_household_income"], t["renter_pct"], t["vacancy_pct"], t["unemployment_pct"]) == (3000, 85000, 50.0, 5.0, 4.0)
    assert meta["acs"]["tracts"]["980000"]["median_household_income"] is None   # ACS sentinel -> null
    assert result["quality"]["acs"]["sum_vs_county_pct_diff"] == 0.0
    assert json.loads((tmp_path / "comps.json").read_text()) == [] and meta["comps"]["count"] == 0

    q = result["quality"]["fields"]
    assert q["oz_lists"]["matched"] == 2
    assert q["tract_2020"]["mismatches"] == [] or all(m["apn"] != "071-220-016" for m in q["tract_2020"]["mismatches"])
    assert q["situs1"]["matched"] == 1
    assert q["polygon_sqft"]["matched"] == 1
    assert q["land_use"]["matched"] == 1  # "NURSERIES,GREENHOUSES" == "Nurseries, Greenhouses" after normalizing
    # 1115 State St: 0.03 ac vs 14,796 SF polygon is a >10% gap
    assert result["quality"]["consistency"]["acreage_vs_polygon_gap_over_10pct"] == 1


def test_build_warns_without_census_key(tmp_path, small_page, monkeypatch):
    monkeypatch.delenv("CENSUS_API_KEY", raising=False)
    s = FakeSession([parcel_feature("071-220-016", "5320 OVERPASS RD", 45207, 1.14)], [])
    result = b.build(tmp_path, session=s)
    assert result["meta"]["acs"] is None
    assert any("CENSUS_API_KEY" in w for w in result["meta"]["warnings"])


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
             "lu": r["expected_use_description"].upper() or None, "x": -119.8, "y": 34.4,
             "t10": r["expected_tract_2010"][5:] or None, "t20": r["expected_tract_2020"][5:] or None}
        parcels.append(p)
    oz = {k: {"tracts": REF[k]["tracts"]} for k in ("2018", "2027")}
    assert b.gate_failures(b.quality_report(parcels, oz_lists=oz)) == []



def test_gate_blocks_when_oz_list_differs_from_irs_notice():
    import csv
    rows = [r for r in csv.DictReader(b.GOLDEN.open()) if r["gis_coverage"] == "south_coast"]
    parcels = [{"a": r["apn"], "s": r["expected_situs1"] or "X", "c": "", "ac": 1.0,
                "sf": int(r["expected_polygon_sqft"]) if r["expected_polygon_sqft"] else 1000,
                "t10": r["expected_tract_2010"][5:], "t20": r["expected_tract_2020"][5:], "x": -119.8, "y": 34.4}
               for r in rows]
    oz = {"2018": {"tracts": REF["2018"]["tracts"]}, "2027": {"tracts": REF["2027"]["tracts"][:-1]}}
    assert any("oz_lists" in r for r in b.gate_failures(b.quality_report(parcels, oz_lists=oz)))


def test_gate_blocks_on_wrong_tract():
    import csv
    rows = [r for r in csv.DictReader(b.GOLDEN.open()) if r["gis_coverage"] == "south_coast"]
    parcels = [{"a": r["apn"], "s": r["expected_situs1"] or "X", "c": "", "ac": 1.0,
                "sf": int(r["expected_polygon_sqft"]) if r["expected_polygon_sqft"] else 1000,
                "t10": r["expected_tract_2010"][5:], "t20": "999999", "x": -119.8, "y": 34.4} for r in rows]
    assert any("tract_2020" in r for r in b.gate_failures(b.quality_report(parcels)))


@pytest.mark.parametrize("as_numbers", [False, True])
def test_workbook_parsing_handles_text_and_numeric_tracts(as_numbers):
    got = qoz.tracts_in_workbook(make_xlsx(REF["2027"]["tracts"], as_numbers=as_numbers), "06083")
    assert sorted(got) == REF["2027"]["tracts"]


def test_point_in_tract_with_hole():
    outer = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
    hole = [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]
    tracts = [{"geoid": "A", "rings": [outer, hole], "bbox": (0, 0, 10, 10)}]
    assert census_tracts.assign_tract(1, 1, tracts) == "A"
    assert census_tracts.assign_tract(5, 5, tracts) is None
    assert census_tracts.assign_tract(11, 5, tracts) is None



# ---------- live-site check ----------
from pipeline import livecheck


class LiveSession:
    def __init__(self, meta, parcels, quality, pages=None):
        self.headers = {}
        self.files = {"data/meta.json": meta, "data/parcels.json": parcels, "data/quality.json": quality}
        self.pages = pages or {"": "<h1>CRE Research</h1>", "grid.html": "Comparison grid", "comps.html": "Comps",
                               "grids/catalogs.json": '{"catalogs":{}}', "data/comps.json": "[]", "data/cmbs.json": "[]", "data/sales.json": "[]", "data/zillow.json": "{}", "data/leases_gsa.json": "[]"}

    def get(self, url, params=None, timeout=None):
        path = url.split("/site/", 1)[1]
        if path in self.files:
            return FakeResp(self.files[path], url)
        r = FakeResp(None, url, status=200 if path in self.pages else 404)
        r.text, r.ok = self.pages.get(path, ""), path in self.pages
        return r


def _live_ok():
    meta = {"generated_at": "2026-12-06T03:41:25+00:00", "parcel_count": 1,
            "oz": {"2027": {"period": "2027-01-01 through 2036-12-31"}}}
    parcels = [{"a": "071-220-016", "s": "5320 OVERPASS RD", "t20": "003001"}]
    quality = {"fields": {k: {"compared": 2, "matched": 2} for k in livecheck.GATED}}
    return meta, parcels, quality


def test_livecheck_passes_on_good_site():
    meta, parcels, quality = _live_ok()
    assert livecheck.check("https://x.test/site/", meta["generated_at"], 0, LiveSession(meta, parcels, quality)) == []


def test_livecheck_catches_stale_deploy_and_bad_data():
    meta, parcels, quality = _live_ok()
    stale = livecheck.check("https://x.test/site/", "2099-01-01T00:00:00+00:00", 0, LiveSession(meta, parcels, quality))
    assert stale and "never matched" in stale[0]
    quality["fields"]["oz_lists"]["matched"] = 1
    parcels[0]["t20"] = "999999"
    probs = livecheck.check("https://x.test/site/", meta["generated_at"], 0, LiveSession(meta, parcels, quality, pages={"": "x"}))
    joined = " ".join(probs)
    assert "oz_lists" in joined and "Reference parcel" in joined and "grid.html" in joined



def test_build_joins_comps_to_parcels(tmp_path, small_page, monkeypatch):
    from tests.test_comps import issue
    monkeypatch.delenv("CENSUS_API_KEY", raising=False)
    s = FakeSession([parcel_feature("073-150-002", "26 CASTILIAN DR", 213880, 4.917)], [])
    s.issues = [issue(), issue(number=2, labels=("comp", "rejected"))]
    result = b.build(tmp_path, session=s)
    comps_json = json.loads((tmp_path / "comps.json").read_text())
    assert len(comps_json) == 1 and comps_json[0]["parcel"]["sf"] == 213880 and comps_json[0]["parcel"]["t20"] == "003001"
    assert result["meta"]["comps"]["excluded"] == [{"number": 2, "reason": "labeled rejected"}]



def test_build_collects_cmbs_and_matches_parcel(tmp_path, small_page, monkeypatch):
    monkeypatch.delenv("CENSUS_API_KEY", raising=False)
    monkeypatch.setenv("SEC_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(cmbs, "CACHE", tmp_path / "cache")
    s = FakeSession([parcel_feature("071-220-016", "5320 OVERPASS RD", 45207, 1.14),
                     parcel_feature("079-210-009", "401 STORKE RD", 80000, 1.8)], [])
    s.cmbs_on = True
    result = b.build(tmp_path, session=s)
    recs = json.loads((tmp_path / "cmbs.json").read_text())
    court = next(r for r in recs if r["property_name"] == "Courtyard Marriott Goleta")
    assert court["apn"] == "079-210-009" and court["uw_noi_to_appraised_value_pct"] == 9.49
    assert result["meta"]["cmbs"]["records"] == 2 and result["meta"]["cmbs"]["matched_to_parcel"] == 1
    assert result["quality"]["fields"]["cmbs_reference"]["matched"] == 1


def test_gate_blocks_when_cmbs_parser_regresses():
    import csv
    rows = [r for r in csv.DictReader(b.GOLDEN.open()) if r["gis_coverage"] == "south_coast"]
    parcels = [{"a": r["apn"], "s": r["expected_situs1"] or "X", "c": "", "ac": 1.0,
                "sf": int(r["expected_polygon_sqft"]) if r["expected_polygon_sqft"] else 1000,
                "t10": r["expected_tract_2010"][5:], "t20": r["expected_tract_2020"][5:], "x": -119.8, "y": 34.4} for r in rows]
    bad = [{"source_url": "https://www.sec.gov/Archives/edgar/data/1979859/000153949723001120/n3646_x5-annexa1.htm",
            "property_name": "Courtyard Marriott Goleta", "address": "401 Storke Road", "city": "Goleta",
            "uw_noi": 4428796, "appraised_value": 52500000, "appraisal_date": "3/29/2023", "year_built": "2012", "units": 115}]
    assert any("cmbs_reference" in r for r in b.gate_failures(b.quality_report(parcels, cmbs_records=bad)))


def test_build_collects_county_sales_and_joins_parcel(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    parcels = [parcel_feature("003-463-007", "160 ASH AVE", 7405.0, 0.17)]
    result = b.build(tmp_path, session=FakeSession(parcels, []))
    recs = json.loads((tmp_path / "sales.json").read_text())
    assert recs and all(r["property_use"] in sbc_sales.INCOME_USES for r in recs)
    ash = next(r for r in recs if r["apn"] == "003-463-007")
    assert ash["est_sale_price"] == 4850000 and ash["parcel"]["sf"] == 7405
    assert ash["price_per_land_sf_polygon"] == round(4850000 / 7405, 2)
    ids = [r["id"] for r in recs]
    assert len(ids) == len(set(ids)) and ash["id"].startswith("sale-003-463-007-2026-06-12")
    m = result["meta"]["sales"]
    assert m["records"] == len(recs) and m["matched_to_parcel"] >= 1 and m["arms_length"] < m["records"]
    assert result["meta"]["warnings"] == []
    f = result["quality"]["fields"]["sales_reference"]
    assert f["matched"] == f["compared"]


def test_build_survives_sales_outage(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    s = FakeSession([parcel_feature("071-220-016")], [])
    s.sales_fail = True
    result = b.build(tmp_path, session=s)
    assert json.loads((tmp_path / "sales.json").read_text()) == []
    assert result["meta"]["sales"] is None
    assert any("County recorded sales unavailable" in w for w in result["meta"]["warnings"])


def test_gate_blocks_when_sales_parser_regresses():
    parcels = [{"a": "071-220-016", "s": "5320 OVERPASS RD", "sf": 45207}]
    bad = {"windows": [{"start": "2026-01-01", "end": "2026-06-30"}],
           "records": [{"apn": "003-463-007", "sale_date": "2026-06-12", "address": "160 ASH AVE",
                        "est_sale_price": 485000, "property_use": "Residential 5 or More Units",
                        "acreage": 0.17, "doc_type": "DEED", "pct_reappraisable": 100.0}]}
    reasons = b.gate_failures(b.quality_report(parcels, sales_data=bad))
    assert any("sales_reference" in r for r in reasons)
    # A window that doesn't hold the reference sale isn't scored.
    other = {"windows": [{"start": "2025-01-01", "end": "2025-06-30"}], "records": []}
    assert b.quality_report(parcels, sales_data=other)["fields"]["sales_reference"]["compared"] == 0


def test_build_writes_zillow_context(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    result = b.build(tmp_path, session=FakeSession([parcel_feature("071-220-016")], []))
    zj = json.loads((tmp_path / "zillow.json").read_text())
    assert "93117" in zj["regions"]["zip"] and zj["attribution"].startswith("Data: Zillow")
    assert result["meta"]["zillow"]["regions"]["zip"] == 2
    f = result["quality"]["fields"]["zillow_reference"]
    assert f["compared"] == 4 and f["matched"] == 4
    assert "zillow_reference" not in b.GATED_FIELDS


def test_build_survives_zillow_outage(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    s = FakeSession([parcel_feature("071-220-016")], [])
    s.zillow_fail = True
    result = b.build(tmp_path, session=s)
    assert json.loads((tmp_path / "zillow.json").read_text()) == {"unavailable": True}
    assert any("Zillow Research data unavailable" in w for w in result["meta"]["warnings"])


def test_build_joins_city_zoning_and_checks_reference(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    parcels = [parcel_feature("039-231-036", "1115 STATE ST"), parcel_feature("039-051-022", "1412 EUCLID AVE"),
               parcel_feature("071-220-016", "5320 OVERPASS RD")]
    s = FakeSession(parcels, [])
    result = b.build(tmp_path, session=s)
    by = {p["a"]: p for p in json.loads((tmp_path / "parcels.json").read_text())}
    assert by["039-231-036"]["z"] == "C-G" and by["039-231-036"]["gp"].startswith("Commercial")
    assert by["039-051-022"]["cz"] is True and "cz" not in by["039-231-036"]
    assert by["039-231-036"]["mt"] is True and "mt" not in by["039-051-022"]
    assert "z" not in by["071-220-016"]
    f = result["quality"]["fields"]["zoning_reference"]
    assert f["compared"] == 3 and f["matched"] == 3
    m = result["meta"]["zoning"]
    assert m["zoned_parcels"] == 2 and m["matched_to_parcels"] == 2
    assert m["cross_check"]["compared"] == 2 and m["cross_check"]["matched"] == 1
    assert all("owner" not in x.lower() for x in m["fields_requested"])
    assert result["meta"]["warnings"] == []


def test_city_zoning_falls_back_to_older_layer_copy(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    s = FakeSession([parcel_feature("039-231-036", "1115 STATE ST")], [])
    s.zoning_fail = {city_zoning.LAYERS[0]}
    result = b.build(tmp_path, session=s)
    assert result["meta"]["zoning"]["source"] == city_zoning.LAYERS[1]
    assert any("fell back" in w for w in result["meta"]["warnings"])


def test_build_survives_zoning_outage(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    s = FakeSession([parcel_feature("039-231-036", "1115 STATE ST")], [])
    s.zoning_fail = set(city_zoning.LAYERS)
    result = b.build(tmp_path, session=s)
    assert result["meta"]["zoning"] is None
    assert any("City zoning unavailable" in w for w in result["meta"]["warnings"])
    assert result["quality"]["fields"]["zoning_reference"]["compared"] == 0


def test_gate_blocks_when_zoning_regresses():
    parcels = [{"a": "039-231-036", "s": "1115 STATE ST", "sf": 14796, "z": "C-2", "gp": "Commercial-High Density Residential"}]
    q = b.quality_report(parcels, zoning_data={"parcels": {}})
    assert any("zoning_reference" in r for r in b.gate_failures(q))


def test_zoning_out_fields_never_include_owner_fields():
    m = city_zoning.out_fields(["OBJECTID", "apn", "zone", "luDesignations", "czJurisdiction", "owner", "mAddress1", "ownerName"])
    assert set(m) == {"apn", "zone", "ludesignations", "czjurisdiction"}
    with pytest.raises(RuntimeError):
        city_zoning.out_fields(["OBJECTID", "owner"])


def test_build_geocodes_sales_outside_parcel_layer(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    s = FakeSession([parcel_feature("071-220-016")], [])
    result = b.build(tmp_path, session=s)
    recs = json.loads((tmp_path / "sales.json").read_text())
    lompoc = [r for r in recs if r.get("geo") and r["geo"].get("x") is not None]
    assert lompoc, "non-reference addresses should geocode"
    g = lompoc[0]["geo"]
    assert (g["x"], g["y"], g["t20"], g["t10"]) == (-119.8, 34.45, "003001", "003001")
    assert g["oz_2027"] in (True, False) and g["check_url"].startswith(geocode.ONELINE_URL)
    ash = next(r for r in recs if r["apn"] == "003-463-007")   # a reference address: fake geocoder misses it
    assert ash["geo"]["match"] == "No_Match"
    m = result["meta"]["geocode"]
    assert m["requested"] >= m["matched"] > 0 and any("160 ASH AVE" in u for u in m["unmatched"])
    # Second build: everything comes from the cache, no new request.
    s.calls.clear()
    b.build(tmp_path, session=s)
    assert not any(u == geocode.BATCH_URL for u, _ in s.calls)


def test_geocode_reference_gate():
    ok = [{"key": "224 F ST, LOMPOC, CA 93436", "x": -120.455, "y": 34.641, "t10": "002703", "t20": "002703"}]
    bad = [{**ok[0], "t20": "002704"}]
    parcels = [{"a": "071-220-016", "s": "5320 OVERPASS RD", "sf": 45207}]
    assert b.quality_report(parcels, geocoded=ok)["fields"]["geocode_reference"] == {"compared": 1, "matched": 1, "mismatches": [], "match_rate": 1.0}
    assert any("geocode_reference" in r for r in b.gate_failures(b.quality_report(parcels, geocoded=bad)))


def test_build_survives_geocoder_outage(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    s = FakeSession([parcel_feature("071-220-016")], [])
    orig = s.post
    def post(url, **kw):
        if url == geocode.BATCH_URL:
            return FakeResp(None, url, status=503)
        return orig(url, **kw)
    s.post = post
    result = b.build(tmp_path, session=s)
    assert any("Census Geocoder unavailable" in w for w in result["meta"]["warnings"])


def test_build_attaches_cmbs_monthly_performance(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    monkeypatch.setattr(cmbs, "CACHE", tmp_path / "cache")
    s = FakeSession([parcel_feature("073-060-031", "401 STORKE RD")], [])
    s.cmbs_on = True
    result = b.build(tmp_path, session=s)
    recs = json.loads((tmp_path / "cmbs.json").read_text())
    cy = next(r for r in recs if r["property_name"] == "Courtyard Marriott Goleta")
    perf = cy["performance"]
    assert len(perf) == 2 and perf[-1]["noi"] == 4713923.12 and perf[-1]["occupancy_pct"] == 86.2
    assert perf[-1]["financials_months"] == 6 and perf[-1]["source_url"].endswith("exh_102.xml")
    f = result["quality"]["fields"]["cmbs_monthly_reference"]
    assert (f["compared"], f["matched"]) == (1, 1)
    assert result["meta"]["cmbs"]["monthly"]["records_with_performance"] == 1
    assert "reference" not in result["meta"]["cmbs"]["monthly"]


def test_build_collects_gsa_leases(tmp_path, small_page, monkeypatch):
    monkeypatch.setenv("CENSUS_API_KEY", "test-key")
    s = FakeSession([parcel_feature("071-220-016", "5320 OVERPASS RD")], [])
    result = b.build(tmp_path, session=s)
    leases = json.loads((tmp_path / "leases_gsa.json").read_text())
    assert [l["city"] for l in leases] == ["Goleta"]
    l = leases[0]
    assert l["rsf"] == 12000 and l["apn"] == "071-220-016" and l["parcel"]["sf"] == 1000 and l["rent_per_rsf"] is None
    m = result["meta"]["gsa_leases"]
    assert m["records"] == 1 and m["has_annual_rent"] is False and m["with_rent"] == 0
    assert m["release"] == "2026-12-4-iolp-leases.xlsx"
