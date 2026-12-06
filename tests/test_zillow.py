"""Offline tests for the Zillow Research adapter (pipeline/sources/zillow.py)."""
import json
import pathlib

import pytest

from pipeline.sources import zillow as z

REF = json.loads((pathlib.Path(__file__).parent / "reference" / "zillow_reference.json").read_text())

# Column layouts copied from the real files (2026-11-16 release).
LEAD = {
    "zip": ["RegionID", "SizeRank", "RegionName", "RegionType", "StateName", "State", "City", "Metro", "CountyName"],
    "city": ["RegionID", "SizeRank", "RegionName", "RegionType", "StateName", "State", "Metro", "CountyName"],
    "county": ["RegionID", "SizeRank", "RegionName", "RegionType", "StateName", "State", "Metro", "StateCodeFIPS", "MunicipalCodeFIPS"],
    "metro": ["RegionID", "SizeRank", "RegionName", "RegionType", "StateName"],
}
MONTH_ENDS = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}


def months(start=2015, end=(2026, 10)):
    out = []
    for y in range(start, end[0] + 1):
        for m in range(1, 13):
            if (y, m) > end:
                return out
            out.append(f"{y}-{m:02d}-{MONTH_ENDS[m]}")
    return out


SB = {
    "zip": [["97135", "802", "93117", "zip", "CA", "CA", "Goleta", "Santa Maria-Santa Barbara, CA", "Santa Barbara County"],
            ["97124", "3408", "93101", "zip", "CA", "CA", "Santa Barbara", "Santa Maria-Santa Barbara, CA", "Santa Barbara County"]],
    "city": [["13712", "374", "Santa Barbara", "city", "CA", "CA", "Santa Maria-Santa Barbara, CA", "Santa Barbara County"]],
    "county": [["3229", "159", "Santa Barbara County", "county", "CA", "CA", "Santa Maria-Santa Barbara, CA", "06", "083"]],
    "metro": [["753917", "124", "Santa Maria, CA", "msa", "CA"]],
}
OTHER = {
    "zip": ["97104", "105", "93033", "zip", "CA", "CA", "Oxnard", "Oxnard-Thousand Oaks-Ventura, CA", "Ventura County"],
    "city": ["13150", "139", "Oxnard", "city", "CA", "CA", "Oxnard-Thousand Oaks-Ventura, CA", "Ventura County"],
    "county": ["2061", "74", "Ventura County", "county", "CA", "CA", "Oxnard-Thousand Oaks-Ventura, CA", "06", "111"],
    "metro": ["394952", "71", "Oxnard, CA", "msa", "CA"],
}


def ref_value(dataset, geo, region):
    return next((r["value"] for r in REF["records"] if (r["dataset"], r["geo"], r["region"]) == (dataset, geo, region)), None)


def make_csv(dataset, geo, blank_before=None):
    """A file shaped like Zillow's: lead columns, then one column per month-end."""
    ms = months()
    lines = [",".join(LEAD[geo] + ms)]
    for lead in SB[geo] + [OTHER[geo]]:
        last = ref_value(dataset, geo, lead[2]) or (3000.0 if dataset.startswith("zori") else 900000.0)
        vals = [f"{last * (0.6 + 0.4 * i / (len(ms) - 1))!r}" for i in range(len(ms))]
        if blank_before and lead[2] == "93117":
            vals = ["" if m < blank_before else v for m, v in zip(ms, vals)]
        lines.append(",".join(f'"{c}"' if "," in c else c for c in lead) + "," + ",".join(vals))
    return "\n".join(lines) + "\n"


def test_filter_keeps_only_county_rows():
    for geo in ("zip", "city", "county", "metro"):
        rows = z.filter_lines(make_csv("zori_all", geo).splitlines(), geo)
        assert [r["RegionName"] for r in rows] == [lead[2] for lead in SB[geo]], geo


def test_filter_rejects_unexpected_header():
    with pytest.raises(ValueError):
        z.filter_lines(["a,b,c", "1,2,3"], "zip")


def test_summarize_latest_and_changes():
    row = z.filter_lines(make_csv("zori_all", "county").splitlines(), "county")[0]
    s = z.summarize(row, "$/month")
    assert s["month"] == "2026-10" and s["latest"] == round(3419.4973307476835, 2)
    assert s["latest_raw"] == repr(3419.4973307476835)
    assert len(s["series"]) == 120 and s["series"][-1][0] == "2026-10"
    vals = dict(s["series"])
    assert s["yoy_pct"] == round(100 * (vals["2026-10"] - vals["2025-10"]) / vals["2025-10"], 1)
    zhvi = z.summarize(z.filter_lines(make_csv("zhvi", "county").splitlines(), "county")[0], "$")
    assert zhvi["latest"] == round(1000064.8878316659)


def test_summarize_handles_short_history():
    row = z.filter_lines(make_csv("zori_all", "zip", blank_before="2024-01").splitlines(), "zip")[0]
    s = z.summarize(row, "$/month")
    assert s["yoy_pct"] is not None and s["five_yr_pct"] is None


def test_zip_of():
    assert z.zip_of("GOLETA, CA 93117") == "93117" and z.zip_of("SANTA BARBARA, CA 93101-1234") == "93101"
    assert z.zip_of("GOLETA, CA") is None


class Resp:
    def __init__(self, text="", lm="Mon, 16 Nov 2026 16:55:11 GMT", status=200):
        self.text, self.status_code, self.headers = text, status, {"Last-Modified": lm}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_lines(self, decode_unicode=False):
        # Like requests on a response with no charset: bytes, and a BOM on the first line.
        data = ("\ufeff" + self.text).encode("utf-8")
        return iter(data.splitlines())


class ZSession:
    def __init__(self):
        self.gets, self.lm = [], "Mon, 16 Nov 2026 16:55:11 GMT"

    def head(self, url, **kw):
        return Resp(lm=self.lm)

    def get(self, url, stream=False, **kw):
        self.gets.append(url)
        path = url[len(z.BASE):]
        ds = next(k for k, v in z.DATASETS.items() if path in v["files"].values())
        geo = next(g for g, p in z.DATASETS[ds]["files"].items() if p == path)
        return Resp(make_csv(ds, geo), lm=self.lm)


def test_collect_builds_regions_and_uses_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(z, "CACHE", tmp_path)
    s = ZSession()
    out = z.collect(s)
    n_files = sum(len(d["files"]) for d in z.DATASETS.values())
    assert len(s.gets) == n_files and len(out["files"]) == n_files
    r = out["regions"]
    assert set(r["zip"]) == {"93117", "93101"} and r["zip"]["93117"]["city"] == "Goleta"
    assert r["zip"]["93117"]["zori_all"]["latest"] == round(5405.856837606837, 2)
    assert r["metro"]["Santa Maria, CA"]["zori_mf"]["latest"] == round(2995.313938731991, 2)
    assert "zori_mf" not in r["county"]["Santa Barbara County"]
    assert "Zillow" in out["attribution"]
    # Same Last-Modified: nothing re-downloaded.
    s.gets.clear()
    out2 = z.collect(s)
    assert s.gets == [] and all(f["cached"] for f in out2["files"])
    # New release: everything re-downloaded.
    s.lm = "Wed, 16 Dec 2026 16:55:11 GMT"
    z.collect(s)
    assert len(s.gets) == n_files
