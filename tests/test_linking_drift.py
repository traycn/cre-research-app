"""Offline tests for record linking and build drift checks."""
import json

from pipeline import build as b
from pipeline import drift, linking


def sale(id_, apn, date, price, arms=True, address="406 ELLWOOD BEACH DR", city="GOLETA, CA 93117"):
    return {"id": id_, "apn": apn, "sale_date": date, "est_sale_price": price, "arms_length": arms,
            "address": address, "city_line": city}


def test_repeat_sales_get_prior_sale_and_cagr():
    s = [sale("a", "079-551-016", "2016-07-01", 2000000), sale("b", "079-551-016", "2021-07-01", 2600000),
         sale("c", "079-551-016", "2021-09-01", 2650000), sale("x", "079-551-016", "2019-01-01", None, arms=False),
         sale("d", "001-000-001", "2020-01-01", 500000)]
    assert linking.link_repeat_sales(s) == 2
    by = {r["id"]: r for r in s}
    assert "prior_sale" not in by["a"] and by["a"]["sales_on_parcel"] == 4
    p = by["b"]["prior_sale"]
    assert p["id"] == "a" and p["price"] == 2000000 and abs(p["years"] - 5.0) < 0.01
    assert p["annualized_pct"] == round(100 * ((2600000 / 2000000) ** (1 / p["years"]) - 1), 1)
    assert by["c"]["prior_sale"]["id"] == "b" and by["c"]["prior_sale"]["annualized_pct"] is None  # < 6 months apart
    assert "prior_sale" not in by["d"] and by["d"]["sales_on_parcel"] == 1


def test_sales_link_to_cmbs_by_apn_then_address():
    s = [sale("s1", "073-060-031", "2018-01-01", 30000000, address="401 STORKE RD"),
         sale("s2", "121-153-007", "2024-01-01", 1250000, address="1650 E SKYWAY DR", city="SANTA MARIA, CA 93455"),
         sale("s3", "999-999-999", "2024-01-01", 1, address="1650 E SKYWAY DR", city="LOMPOC, CA 93436")]
    loans = [{"id": "c1", "apn": "073-060-031", "address": "401 Storke Road", "city": "Goleta"},
             {"id": "c2", "apn": None, "address": "1650 East Skyway Drive", "city": "Santa Maria"},
             {"id": "c3", "apn": None, "address": "1 Nowhere Lane", "city": "Goleta"}]
    assert linking.link_sales_cmbs(s, loans) == 2
    assert loans[0]["sale_ids"] == ["s1"] and loans[1]["sale_ids"] == ["s2"] and loans[2]["sale_ids"] == []
    assert s[0]["cmbs_ids"] == ["c1"] and s[2]["cmbs_ids"] == []  # same street, different city: not linked


def test_drift_compare_levels():
    prev = {"generated_at": "2026-12-05T00:00:00+00:00", "parcel_count": 53512, "sales": {"records": 800, "arms_length": 590},
            "cmbs": {"records": 21}, "zoning": {"zoned_parcels": 29044}}
    cur = {"parcel_count": 50000, "sales": {"records": 2400, "arms_length": 1700}, "cmbs": {"records": 0}, "zoning": None}
    d = drift.compare(prev, cur)
    lv = {c["metric"]: c["level"] for c in d["checks"]}
    assert lv == {"parcels": "gate", "sales_records": "ok", "sales_arms_length": "ok", "cmbs_records": "warning", "zoned_parcels": "warning"}
    assert drift.compare(None, cur)["checks"] == []


def test_build_reports_drift_against_live_meta(tmp_path, monkeypatch):
    from tests import test_build as tb
    monkeypatch.setenv("CENSUS_API_KEY", "k")
    monkeypatch.setattr(b, "PAGE_SIZE", 2)
    monkeypatch.setattr(b.time, "sleep", lambda s: None)
    s = tb.FakeSession([tb.parcel_feature("071-220-016")], [])
    live = {"generated_at": "2026-12-05T00:00:00+00:00", "parcel_count": 53512}
    orig = s.get

    def get(url, params=None, timeout=None, headers=None, stream=False):
        if url == drift.DEFAULT_SITE + "data/meta.json":
            return tb.FakeResp(live, url)
        return orig(url, params=params, timeout=timeout, headers=headers, stream=stream)

    s.get = get
    result = b.build(tmp_path, session=s)
    d = json.loads((tmp_path / "meta.json").read_text())["drift"]
    assert d["compared_to"] == live["generated_at"]
    assert next(c for c in d["checks"] if c["metric"] == "parcels")["level"] == "gate"
    assert result["meta"]["drift"]["checks"]


def test_main_refuses_to_publish_on_parcel_drift(tmp_path, monkeypatch, capsys):
    fake = {"meta": {"parcel_count": 1, "warnings": [], "drift": {"checks": [
        {"metric": "parcels", "previous": 53512, "current": 1, "change_pct": -100.0, "level": "gate"}]}},
        "quality": {"fields": {k: {"compared": 0, "matched": 0, "mismatches": [], "match_rate": None} for k in b.GATED_FIELDS}}}
    monkeypatch.setattr(b, "build", lambda out, limit=None: fake)
    assert b.main(["--out", str(tmp_path)]) == 1
    assert "drift: parcels" in capsys.readouterr().out
