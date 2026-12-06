"""Comparison grid engine (IREM Management Plan Handbook, pp. 33-34, layout p. 41).

Method:
  effective rent = base rental rate - concessions + expense pass-throughs + tenant-paid improvements
  adjusted effective rent = effective rent + sum(feature adjustments)
  market rent = average of comps' adjusted effective rents (median and range also reported)
  gross potential income = market rent x subject rentable SF (or units)

Sign rule: a comp rated INFERIOR to the subject gets a POSITIVE adjustment;
SUPERIOR gets a NEGATIVE one. Equal ratings should carry no adjustment.

Every total is recomputed from its parts. If a reported effective rent does not
equal its components, the grid is flagged and cannot be "saved" in strict mode.

CLI:  python -m pipeline.grid site/grids/irem-sample.json [--csv out.csv]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import statistics
import sys
from decimal import ROUND_HALF_UP, Decimal

from .grid_features import CATALOGS, FACT_ROWS, RATING_MAX_AGE_DAYS, rating_rank

TOL = 0.005  # dollars


def r2(x: float) -> float:
    """Round to cents, half away from zero (money convention; matches grid-engine.js)."""
    return float(Decimal(repr(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _num(v):
    if v is None or v == "":
        return None
    return float(v)


def rows_for(grid: dict) -> list[dict]:
    return grid.get("rows") or CATALOGS[grid["property_type"]]


def effective_rent(rent: dict) -> dict:
    base = _num(rent.get("base"))
    parts = {k: _num(rent.get(k)) or 0.0 for k in ("concessions", "pass_throughs", "tenant_improvements")}
    computed = None if base is None else r2(base - parts["concessions"] + parts["pass_throughs"] + parts["tenant_improvements"])
    reported = _num(rent.get("effective_reported"))
    used = reported if reported is not None else computed
    reconciles = None if (computed is None or reported is None) else abs(computed - reported) <= TOL
    return {"base": base, **parts, "computed": computed, "reported": reported, "used": used, "reconciles": reconciles}


def compare(kind: str, subject_value, comp_value) -> int | None:
    """+1 comp superior, -1 comp inferior, 0 equal, None if not comparable."""
    if kind == "text":
        return None
    if kind == "rating":
        s, c = rating_rank(subject_value), rating_rank(comp_value)
    else:
        s, c = _num(subject_value), _num(comp_value)
        if kind == "lower_better" and s is not None and c is not None:
            s, c = -s, -c
    if s is None or c is None:
        return None
    return (c > s) - (c < s)


def _as_of(grid: dict) -> dt.date:
    v = grid.get("as_of")
    return dt.date.fromisoformat(v) if v else dt.datetime.now(dt.timezone.utc).date()


def rating_issues(name: str, col: dict, rows: list[dict], as_of: dt.date) -> list[dict]:
    """Ratings are observations: they need a rater and a date, and go stale after 12 months."""
    feats = col.get("features", {})
    rated = any(row["kind"] == "rating" and feats.get(row["key"], {}).get("value") not in (None, "") for row in rows)
    if not rated:
        return []
    out = []
    if not col.get("rated_by") or not col.get("rated_on"):
        missing = " and ".join(x for x, k in (("rater", "rated_by"), ("date", "rated_on")) if not col.get(k))
        out.append({"level": "warning", "comp": name, "field": "rated_by",
                    "message": f"Ratings have no {missing}; record who inspected and when"})
    if col.get("rated_on"):
        age = (as_of - dt.date.fromisoformat(col["rated_on"])).days
        if age > RATING_MAX_AGE_DAYS:
            out.append({"level": "warning", "comp": name, "field": "rated_on",
                        "message": f"Ratings are {age} days old (over 12 months); re-inspect"})
    return out


def compute(grid: dict) -> dict:
    rows = rows_for(grid)
    subject = grid["subject"]
    issues: list[dict] = []
    comps_out = []
    as_of = _as_of(grid)
    issues += rating_issues(subject.get("name") or "Subject", subject, rows, as_of)

    for i, comp in enumerate(grid["comps"]):
        name = comp.get("name") or f"Comparable {i + 1}"
        eff = effective_rent(comp.get("rent", {}))
        if eff["reconciles"] is False:
            issues.append({
                "level": "error", "comp": name, "field": "effective_rent",
                "message": (f"Reported effective rent ${eff['reported']:.2f} does not equal base ${eff['base']:.2f}"
                            f" - concessions ${eff['concessions']:.2f} + pass-throughs ${eff['pass_throughs']:.2f}"
                            f" + tenant-paid improvements ${eff['tenant_improvements']:.2f} = ${eff['computed']:.2f}"),
            })
        if eff["used"] is None:
            issues.append({"level": "error", "comp": name, "field": "effective_rent", "message": "No rent entered"})

        total = 0.0
        for row in rows:
            cell = comp.get("features", {}).get(row["key"], {})
            adj = _num(cell.get("adj")) or 0.0
            total += adj
            rel = compare(row["kind"], subject.get("features", {}).get(row["key"], {}).get("value"), cell.get("value"))
            if rel is None:
                if adj and row["kind"] != "text":
                    issues.append({"level": "warning", "comp": name, "field": row["key"],
                                   "message": f"{row['label']}: adjustment {adj:+.2f} without comparable ratings for subject and comp"})
                continue
            if rel > 0 and adj > 0:
                issues.append({"level": "error", "comp": name, "field": row["key"],
                               "message": f"{row['label']}: comp is superior but adjusted upward ({adj:+.2f}); should be negative"})
            elif rel < 0 and adj < 0:
                issues.append({"level": "error", "comp": name, "field": row["key"],
                               "message": f"{row['label']}: comp is inferior but adjusted downward ({adj:+.2f}); should be positive"})
            elif rel == 0 and adj:
                issues.append({"level": "warning", "comp": name, "field": row["key"],
                               "message": f"{row['label']}: rated equal to subject but adjusted {adj:+.2f}"})

        issues += rating_issues(name, comp, rows, as_of)
        total = r2(total)
        adjusted = None if eff["used"] is None else r2(eff["used"] + total)
        comps_out.append({"name": name, "effective": eff, "total_adjustments": total, "adjusted_effective_rent": adjusted})

    if len(grid["comps"]) < 3:
        issues.append({"level": "warning", "comp": None, "field": "comps",
                       "message": f"IREM requires at least three comparables; this grid has {len(grid['comps'])}"})

    adj_rents = [c["adjusted_effective_rent"] for c in comps_out if c["adjusted_effective_rent"] is not None]
    market = None
    if adj_rents:
        market = {
            "average": r2(sum(adj_rents) / len(adj_rents)),
            "median": r2(statistics.median(adj_rents)),
            "low": min(adj_rents), "high": max(adj_rents), "n": len(adj_rents),
        }
    size = _num(subject.get("rentable_sf")) or _num(subject.get("units"))
    gpi = r2(market["average"] * size) if market and size else None

    return {
        "comps": comps_out,
        "market_rent": market,
        "gross_potential_income": gpi,
        "issues": issues,
        "errors": sum(1 for x in issues if x["level"] == "error"),
        "warnings": sum(1 for x in issues if x["level"] == "warning"),
    }


def validate_for_save(grid: dict) -> list[str]:
    """Strict mode: messages that block saving a grid (empty = OK)."""
    return [x["message"] for x in compute(grid)["issues"] if x["level"] == "error"]


def to_csv(grid: dict) -> str:
    """Export in the p. 41 layout: one row per line item, Description/+/- Adj per comp."""
    res = compute(grid)
    rows = rows_for(grid)
    out = io.StringIO()
    w = csv.writer(out)
    names = [c.get("name", f"Comparable {i + 1}") for i, c in enumerate(grid["comps"])]
    w.writerow(["", "Subject"] + sum(([n, ""] for n in names), []))
    w.writerow(["Property name", grid["subject"].get("name", "")] + sum(([n, ""] for n in names), []))
    for label, key in (("Base rental rate", "base"), ("- Concessions", "concessions"),
                       ("+ Exp. pass-throughs", "pass_throughs"), ("+ Tenant-paid improv.", "tenant_improvements"),
                       ("= Effective rent", "used")):
        w.writerow([label, ""] + sum(([c["effective"][key], ""] for c in res["comps"]), []))
    cols = [grid["subject"]] + grid["comps"]
    if any(c.get("apn") for c in cols):
        w.writerow(["Public record facts"])
        w.writerow(["APN"] + sum(([c.get("apn", "")] + ([""] if j else []) for j, c in enumerate(cols)), []))
        for fr in FACT_ROWS:
            w.writerow([fr["label"]] + sum(([c.get("facts", {}).get(fr["key"], "")] + ([""] if j else []) for j, c in enumerate(cols)), []))
    if any(c.get("rated_by") or c.get("rated_on") for c in cols):
        w.writerow(["Rated by"] + sum(([c.get("rated_by", "")] + ([""] if j else []) for j, c in enumerate(cols)), []))
        w.writerow(["Rated on"] + sum(([c.get("rated_on", "")] + ([""] if j else []) for j, c in enumerate(cols)), []))
    w.writerow(["Categories", "Description"] + sum((["Description", "+/- Adj"] for _ in names), []))
    group = None
    for row in rows:
        if row["group"] and row["group"] != group:
            group = row["group"]
            w.writerow([group + ":"])
        label = ("  " if row["group"] else "") + row["label"]
        subj = grid["subject"].get("features", {}).get(row["key"], {}).get("value", "")
        cells = []
        for c in grid["comps"]:
            cell = c.get("features", {}).get(row["key"], {})
            cells += [cell.get("value", ""), cell.get("adj", "")]
        w.writerow([label, subj] + cells)
    w.writerow(["Total rent adjustments", ""] + sum(([c["total_adjustments"], ""] for c in res["comps"]), []))
    w.writerow(["Adjusted effective rent", ""] + sum(([c["adjusted_effective_rent"], ""] for c in res["comps"]), []))
    w.writerow(["Average adjusted effective rent", res["market_rent"]["average"] if res["market_rent"] else ""])
    w.writerow([f"All figures are {grid.get('rent_unit', 'per annual rentable square foot')}."])
    return out.getvalue()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("grid", help="grid JSON file")
    ap.add_argument("--csv", help="write the p. 41-layout CSV here")
    args = ap.parse_args(argv)
    grid = json.load(open(args.grid, encoding="utf-8"))
    res = compute(grid)
    print(json.dumps({k: res[k] for k in ("market_rent", "gross_potential_income", "errors", "warnings")}, indent=2))
    for x in res["issues"]:
        print(f"[{x['level']}] {x['comp'] or ''} {x['message']}")
    if args.csv:
        open(args.csv, "w", encoding="utf-8", newline="").write(to_csv(grid))
    return 0


if __name__ == "__main__":
    sys.exit(main())
