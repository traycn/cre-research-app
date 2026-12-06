"""Comp intake: parsing GitHub issue-form bodies, normalization, inclusion rules."""
import copy
import pathlib

import pytest

from pipeline.sources import comps

BODY = (pathlib.Path(__file__).parent / "fixtures" / "comp_issue_lease.md").read_text()


def issue(number=1, body=BODY, labels=("comp", "needs-review"), **kw):
    return {"number": number, "body": body, "labels": [{"name": n} for n in labels], "html_url": f"https://github.com/o/r/issues/{number}",
            "user": {"login": "broker1"}, "created_at": "2026-12-05T20:00:00Z", "updated_at": "2026-12-05T20:00:00Z", "state": "open", **kw}


def test_form_labels_cover_all_inputs():
    labels = comps.form_labels()
    for key in ("comp_type", "property_type", "apn", "base_rent", "rent_period", "lease_type", "noi", "cap_rate", "license"):
        assert key in labels.values()


def test_parse_and_normalize_lease_comp():
    got, excluded = comps.from_issues([issue()])
    assert excluded == [] and len(got) == 1
    c = got[0]
    assert (c["comp_type"], c["property_type"], c["apn"], c["date"]) == ("lease", "industrial", "073-150-002", "2026-09-15")
    r = c["rent"]
    # $1.65/SF/mo NNN -> $19.80/SF/yr; concessions 0.10/mo -> 1.20; pass-throughs 0.35/mo -> 4.20
    assert (r["base"], r["concessions"], r["pass_throughs"], r["effective"]) == (19.8, 1.2, 4.2, 22.8)
    assert r["unit"] == "per annual rentable square foot" and r["lease_type"] == "NNN"
    assert c["rsf"] == 24000 and c["usf"] == 22500 and c["load_factor"] == 1.067
    assert c["sale_price"] is None and c["problems"] == []
    assert c["submitted_by"] == "broker1" and c["verified"] is False


def test_verified_and_rejected_labels():
    got, _ = comps.from_issues([issue(labels=("comp", "verified"))])
    assert got[0]["verified"] is True
    got, excluded = comps.from_issues([issue(labels=("comp", "rejected"))])
    assert got == [] and excluded[0]["reason"] == "labeled rejected"


def test_excluded_without_permission():
    got, excluded = comps.from_issues([issue(body=BODY.replace("- [X] I have", "- [ ] I have"))])
    assert got == [] and excluded[0]["reason"] == "permission not granted"


def test_ignores_non_comp_issues_and_prs():
    got, excluded = comps.from_issues([issue(labels=("bug",)), issue(number=2, pull_request={})])
    assert got == [] and excluded == []


def test_sale_comp_cap_rate_checks():
    raw = {"comp_type": "Sale", "property_type": "Retail", "apn": "037211032", "date": "2026-03-01",
           "sale_price": "$2.4M", "noi": "132,000", "cap_rate": "6.5", "building_sf": "1,820"}
    c = comps.normalize(raw)
    assert c["sale_price"] == 2_400_000 and c["cap_rate_from_noi"] == 5.5 and c["price_per_sf"] == 1318.68
    assert any("differs from NOI / price" in p for p in comps.problems(c))


def test_problems_flag_missing_essentials():
    c = comps.normalize({"comp_type": "Lease", "base_rent": "2.10", "apn": "12-3", "date": "Sept 2026"})
    probs = comps.problems(c)
    assert any("APN" in p for p in probs) and any("Date" in p for p in probs) and any("period" in p for p in probs)


@pytest.mark.parametrize("text,expected", [("$1,250,000", 1250000), ("2.4M", 2400000), ("850k", 850000), ("", None), ("n/a", None)])
def test_number_parsing(text, expected):
    assert comps._number(text) == expected
