"""Grid engine tests. The IREM handbook sample (p. 41) is the reference case."""
import copy
import csv
import io
import json
import pathlib

import pytest

from pipeline.grid import compute, effective_rent, to_csv, validate_for_save
from pipeline.grid_features import CATALOGS, rating_rank

SAMPLE = pathlib.Path(__file__).resolve().parent.parent / "site" / "grids" / "irem-sample.json"


@pytest.fixture
def sample():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def test_reproduces_irem_sample_totals(sample):
    r = compute(sample)
    assert [c["total_adjustments"] for c in r["comps"]] == [-2.25, -1.75, 3.50]
    assert [c["adjusted_effective_rent"] for c in r["comps"]] == [15.75, 17.25, 19.50]
    assert r["market_rent"]["average"] == 17.50          # handbook's concluded market rent
    assert r["market_rent"]["median"] == 17.25
    assert (r["market_rent"]["low"], r["market_rent"]["high"]) == (15.75, 19.50)


def test_flags_sample_effective_rent_inconsistency(sample):
    r = compute(sample)
    recon = [x for x in r["issues"] if x["field"] == "effective_rent"]
    assert len(recon) == 3 and all(x["level"] == "error" for x in recon)
    assert "$18.00" in recon[0]["message"] and "$12.00" in recon[0]["message"]
    assert validate_for_save(sample)  # strict mode blocks saving as printed


def test_sample_adjustment_signs_are_consistent(sample):
    sign_issues = [x for x in compute(sample)["issues"] if x["field"] not in ("effective_rent", "rated_by", "rated_on")]
    assert sign_issues == []


def test_sample_warns_ratings_are_undated(sample):
    w = [x for x in compute(sample)["issues"] if x["field"] == "rated_by"]
    assert len(w) == 4 and all("no date" in x["message"] for x in w)


def test_rating_staleness(sample):
    g = copy.deepcopy(sample)
    g["as_of"] = "2026-12-05"
    for col in [g["subject"]] + g["comps"]:
        col["rated_on"] = "2026-06-01"
    g["comps"][0]["rated_on"] = "2025-11-01"
    r = compute(g)
    stale = [x for x in r["issues"] if x["field"] == "rated_on"]
    assert len(stale) == 1 and "399 days" in stale[0]["message"]
    assert not [x for x in r["issues"] if x["field"] == "rated_by"]


def test_no_rater_warning_without_ratings(sample):
    g = copy.deepcopy(sample)
    g["comps"][2] = {"name": "Blank", "rent": {"base": 15}, "features": {}}
    assert not [x for x in compute(g)["issues"] if x["comp"] == "Blank" and x["field"] == "rated_by"]


def test_csv_includes_parcel_facts_and_raters(sample):
    g = copy.deepcopy(sample)
    g["subject"].update({"apn": "071-220-016", "facts": {"lot_sf": 45207, "land_use": "NURSERIES,GREENHOUSES"}})
    rows = list(csv.reader(io.StringIO(to_csv(g))))
    labels = [r[0] for r in rows if r]
    assert "Public record facts" in labels and "Rated by" in labels
    apn = next(r for r in rows if r and r[0] == "APN")
    assert apn[1] == "071-220-016"


def test_reconciled_version_saves(sample):
    g = copy.deepcopy(sample)
    for comp, pt in zip(g["comps"], (6.00, 6.00, 3.00)):   # pass-throughs that bridge base to effective
        comp["rent"]["pass_throughs"] = pt
    assert validate_for_save(g) == []
    assert compute(g)["market_rent"]["average"] == 17.50


def test_effective_rent_formula():
    e = effective_rent({"base": 20, "concessions": 2, "pass_throughs": 5, "tenant_improvements": 1})
    assert e["computed"] == 24.0 and e["used"] == 24.0 and e["reconciles"] is None


@pytest.mark.parametrize("comp_rating,adj,expect", [
    ("Great", +1.00, "should be negative"),   # superior comp adjusted up
    ("Fair", -1.00, "should be positive"),    # inferior comp adjusted down
    ("Good", +0.50, "rated equal"),           # equal but adjusted
])
def test_sign_rule_violations(sample, comp_rating, adj, expect):
    g = copy.deepcopy(sample)
    g["comps"][0]["features"]["exterior"] = {"value": comp_rating, "adj": adj}
    msgs = [x["message"] for x in compute(g)["issues"] if x["field"] == "exterior"]
    assert msgs and expect in msgs[0]


def test_lower_age_is_superior(sample):
    g = copy.deepcopy(sample)
    g["comps"][1]["features"]["age"] = {"value": 14, "adj": +0.75}   # newer comp adjusted up -> wrong
    assert any("should be negative" in x["message"] for x in compute(g)["issues"] if x["field"] == "age")


def test_fewer_than_three_comps_warns(sample):
    g = copy.deepcopy(sample)
    g["comps"] = g["comps"][:2]
    assert any(x["field"] == "comps" for x in compute(g)["issues"])


def test_gross_potential_income(sample):
    assert compute(sample)["gross_potential_income"] == 17.50 * 75000


def test_csv_export_layout(sample):
    rows = list(csv.reader(io.StringIO(to_csv(sample))))
    labels = [r[0] for r in rows if r]
    for needed in ("Base rental rate", "- Concessions", "+ Exp. pass-throughs", "+ Tenant-paid improv.",
                   "= Effective rent", "Building condition:", "Building systems:", "Parking:",
                   "Total rent adjustments", "Adjusted effective rent", "Average adjusted effective rent"):
        assert needed in labels
    avg = next(r for r in rows if r and r[0] == "Average adjusted effective rent")
    assert float(avg[1]) == 17.50


def test_rating_scale():
    assert rating_rank("Poor") < rating_rank("Fair") < rating_rank("Good") < rating_rank("Great") < rating_rank("Excellent")
    assert rating_rank("Great") == rating_rank("very good")
    assert rating_rank("n/a") is None


@pytest.mark.parametrize("ptype", ["office", "industrial", "retail", "multifamily"])
def test_catalogs_are_well_formed(ptype):
    rows = CATALOGS[ptype]
    keys = [r["key"] for r in rows]
    assert len(keys) == len(set(keys))
    assert all(r["kind"] in {"rating", "lower_better", "higher_better", "text"} for r in rows)
    assert {"location_access", "age", "market_presence"} <= set(keys)


# ---------- browser engine parity ----------
import shutil
import subprocess

from pipeline.grid_features import FACT_ROWS, RATING_ALIASES, RATING_MAX_AGE_DAYS, RATING_SCALE

ROOT = SAMPLE.parent.parent.parent
CATALOGS_JSON = ROOT / "site" / "grids" / "catalogs.json"


def test_site_catalogs_match_python():
    site = json.loads(CATALOGS_JSON.read_text(encoding="utf-8"))
    assert site == {"rating_scale": RATING_SCALE, "rating_aliases": RATING_ALIASES, "catalogs": CATALOGS,
                    "fact_rows": FACT_ROWS, "rating_max_age_days": RATING_MAX_AGE_DAYS}, (
        "site/grids/catalogs.json is stale; regenerate it from pipeline/grid_features.py")


def _variants(sample):
    """The sample plus edited versions that exercise every rule."""
    out = [sample]
    g = copy.deepcopy(sample)
    for comp, pt in zip(g["comps"], (6.00, 6.00, 3.00)):
        comp["rent"]["pass_throughs"] = pt
    out.append(g)
    g = copy.deepcopy(sample)
    g["comps"][0]["features"]["exterior"] = {"value": "Great", "adj": 1.0}
    g["comps"][1]["features"]["age"] = {"value": 14, "adj": 0.75}
    g["comps"][2]["features"]["grounds"] = {"value": "Good", "adj": 0.25}
    g["comps"][2]["features"]["parking_type"] = {"value": "Surface", "adj": -0.10}
    g["comps"] = g["comps"] + [{"name": "E Property", "rent": {"base": 21, "concessions": 1.5, "tenant_improvements": 0.5},
                                "features": {"hvac_efficiency": {"value": "Excellent", "adj": -0.5}}}]
    out.append(g)
    g = copy.deepcopy(sample)
    g["comps"] = g["comps"][:2]
    out.append(g)
    g = copy.deepcopy(sample)
    g["as_of"] = "2026-12-05"
    g["subject"]["rated_on"] = "2026-01-15"
    g["comps"][0].update({"rated_by": "", "rated_on": "2024-02-29"})
    g["comps"][1].pop("rated_by")
    out.append(g)
    return out


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_browser_engine_matches_python(sample, tmp_path):
    for i, grid in enumerate(_variants(sample)):
        grid.setdefault("as_of", "2026-12-05")
        p = tmp_path / f"g{i}.json"
        p.write_text(json.dumps(grid))
        js = json.loads(subprocess.run(["node", str(ROOT / "tests" / "grid_parity.js"), str(CATALOGS_JSON), str(p)],
                                       capture_output=True, text=True, check=True).stdout)
        py = compute(grid)
        assert js["market_rent"] == py["market_rent"], i
        assert js["gross_potential_income"] == py["gross_potential_income"], i
        assert [(c["total_adjustments"], c["adjusted_effective_rent"]) for c in js["comps"]] == \
               [(c["total_adjustments"], c["adjusted_effective_rent"]) for c in py["comps"]], i
        assert [(x["level"], x["field"], x["message"]) for x in js["issues"]] == \
               [(x["level"], x["field"], x["message"]) for x in py["issues"]], i
