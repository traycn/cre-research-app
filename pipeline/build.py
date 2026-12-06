"""Nightly data build: writes the static data files the site reads.

Outputs (in --out, default site/data):
  parcels.json  compact parcel list (South Coast, from the county GIS layer)
  meta.json     build time, sources (URL, retrieved_at, row counts), field key, warnings
  quality.json  per-field match rates of the build against tests/golden_parcels.csv

Run:  python -m pipeline.build --out site/data
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import pathlib
import re
import sys
import time

import requests

from pipeline import drift, linking
from pipeline.sources import acs, census_tracts, cmbs, comps as comps_src, qoz, sbc_sales, zillow, city_zoning, geocode, cmbs_abs, gsa_leases

PARCEL_LAYER = (
    "https://services3.arcgis.com/hMpg7vsYb74pEKjX/ArcGIS/rest/services/"
    "ParcelBaseMap/FeatureServer/0/query"
)
LANDUSE_LAYER = (
    "https://gisportal.santabarbaraca.gov/hosting/rest/services/"
    "Assessors_Parcels_County_Public/MapServer/0/query"
)
PAGE_SIZE = 2000
TIMEOUT = 60
RETRIES = 3
USER_AGENT = "cre-research-app data build (GitHub Actions; github.com/traycn/cre-research-app)"
GOLDEN = pathlib.Path(__file__).resolve().parent.parent / "tests" / "golden_parcels.csv"
QOZ_REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "tests" / "reference" / "qoz_06083.json"
CMBS_REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "tests" / "reference" / "cmbs_reference.json"
SALES_REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "tests" / "reference" / "sales_reference.json"
ZILLOW_REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "tests" / "reference" / "zillow_reference.json"
ZONING_REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "tests" / "reference" / "zoning_reference.json"
GEOCODE_REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "tests" / "reference" / "geocode_reference.json"
CMBS_MONTHLY_REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "tests" / "reference" / "cmbs_monthly_reference.json"
COUNTY_PREFIX = "06083"

# Short keys keep parcels.json small; meta.json documents them.
FIELD_KEY = {
    "a": "APN (county assessor, NNN-NNN-NNN)",
    "s": "Situs street address",
    "c": "Situs city, state, ZIP",
    "ac": "Assessor acreage (recorded; 0 on many condo units)",
    "sf": "Parcel polygon area, sq ft (county GIS)",
    "lu": "County assessed land use",
    "x": "Centroid longitude (WGS84)",
    "y": "Centroid latitude (WGS84)",
    "t10": "2010 census tract (last 6 digits; full GEOID = 06083 + t10)",
    "t20": "2020 census tract (last 6 digits; full GEOID = 06083 + t20)",
    "z": "City of Santa Barbara zoning (City parcels only)",
    "gp": "City General Plan / Local Coastal Plan land-use designation",
    "cz": "In the City's Coastal Zone jurisdiction (true when yes)",
    "mt": "Near a major transit stop per the City (true when yes)",
}


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def fetch_all(url: str, params: dict, session: requests.Session, limit: int | None = None) -> list[dict]:
    """Page through an ArcGIS query endpoint with resultOffset. Returns raw features."""
    features: list[dict] = []
    offset = 0
    while True:
        page_size = PAGE_SIZE if limit is None else min(PAGE_SIZE, limit - len(features))
        if page_size <= 0:
            break
        q = {**params, "resultOffset": offset, "resultRecordCount": page_size, "f": "json"}
        payload = None
        for attempt in range(1, RETRIES + 1):
            try:
                resp = session.get(url, params=q, timeout=TIMEOUT)
                resp.raise_for_status()
                payload = resp.json()
                if "error" in payload:
                    raise RuntimeError(payload["error"])
                break
            except Exception as exc:  # noqa: BLE001 - retry any transient failure
                if attempt == RETRIES:
                    raise RuntimeError(f"{url} offset {offset}: {exc}") from exc
                time.sleep(2 * attempt)
        page = payload.get("features", [])
        features.extend(page)
        offset += len(page)
        if not page or not payload.get("exceededTransferLimit") and len(page) < page_size:
            break
        time.sleep(0.2)
    return features


def fetch_parcels(session: requests.Session, limit: int | None = None) -> list[dict]:
    params = {
        "where": "1=1",
        "outFields": "APN,Situs1,Situs2,Acreage,Shape__Area",
        "returnGeometry": "false",
        "returnCentroid": "true",
        "outSR": "4326",
        "orderByFields": "OBJECTID",
    }
    out = []
    for f in fetch_all(PARCEL_LAYER, params, session, limit):
        a = f.get("attributes", {})
        c = f.get("centroid") or {}
        if not a.get("APN"):
            continue
        out.append({
            "a": a["APN"].strip(),
            "s": (a.get("Situs1") or "").strip(),
            "c": (a.get("Situs2") or "").strip(),
            "ac": a.get("Acreage"),
            "sf": round(a["Shape__Area"]) if a.get("Shape__Area") else None,
            "x": round(c["x"], 6) if c.get("x") is not None else None,
            "y": round(c["y"], 6) if c.get("y") is not None else None,
        })
    return out


def fetch_landuse(session: requests.Session, limit: int | None = None) -> dict[str, str]:
    params = {"where": "1=1", "outFields": "apn,landUse", "returnGeometry": "false", "orderByFields": "OBJECTID"}
    lu = {}
    for f in fetch_all(LANDUSE_LAYER, params, session, limit):
        a = f.get("attributes", {})
        if a.get("apn") and a.get("landUse"):
            lu[a["apn"].strip()] = a["landUse"].strip()
    return lu


def _norm(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def quality_report(parcels: list[dict], golden_path: pathlib.Path = GOLDEN, tolerance: float = 0.02,
                   oz_lists: dict | None = None, qoz_reference: pathlib.Path = QOZ_REFERENCE,
                   cmbs_records: list[dict] | None = None, cmbs_reference: pathlib.Path = CMBS_REFERENCE,
                   sales_data: dict | None = None, sales_reference: pathlib.Path = SALES_REFERENCE,
                   zillow_data: dict | None = None, zillow_reference: pathlib.Path = ZILLOW_REFERENCE,
                   zoning_data: dict | None = None, zoning_reference: pathlib.Path = ZONING_REFERENCE,
                   geocoded: list[dict] | None = None, geocode_reference: pathlib.Path = GEOCODE_REFERENCE,
                   cmbs_monthly: dict | None = None, cmbs_monthly_reference: pathlib.Path = CMBS_MONTHLY_REFERENCE) -> dict:
    """Score the build against hand-verified golden parcels, field by field."""
    by_apn = {p["a"]: p for p in parcels}
    with golden_path.open(newline="", encoding="utf-8") as f:
        golden = [r for r in csv.DictReader(f) if r["gis_coverage"] == "south_coast"]

    fields = {k: {"compared": 0, "matched": 0, "mismatches": []} for k in
              ("present_in_build", "situs1", "polygon_sqft", "land_use", "tract_2010", "tract_2020", "oz_lists",
               "cmbs_reference", "sales_reference", "zillow_reference", "zoning_reference", "geocode_reference", "cmbs_monthly_reference")}

    def score(field, apn, ok, got=None, expected=None):
        fields[field]["compared"] += 1
        if ok:
            fields[field]["matched"] += 1
        else:
            fields[field]["mismatches"].append({"apn": apn, "got": got, "expected": expected})

    for row in golden:
        p = by_apn.get(row["apn"])
        score("present_in_build", row["apn"], p is not None)
        if p is None or not row["verified_on"]:
            continue
        if row["expected_situs1"]:
            score("situs1", row["apn"], p["s"] == row["expected_situs1"], p["s"], row["expected_situs1"])
        if row["expected_polygon_sqft"]:
            exp = int(row["expected_polygon_sqft"])
            ok = p["sf"] is not None and abs(p["sf"] - exp) / exp <= tolerance
            score("polygon_sqft", row["apn"], ok, p["sf"], exp)
        if row["expected_use_description"]:
            score("land_use", row["apn"], _norm(p.get("lu")) == _norm(row["expected_use_description"]),
                  p.get("lu"), row["expected_use_description"])

    # Tract assignment is checked for every golden parcel with a geocoder-verified tract.
    for row in golden:
        p = by_apn.get(row["apn"])
        if p is None:
            continue
        for vintage, col in (("2010", "expected_tract_2010"), ("2020", "expected_tract_2020")):
            if row.get(col):
                got = COUNTY_PREFIX + p[f"t{vintage[2:]}"] if p.get(f"t{vintage[2:]}") else None
                score(f"tract_{vintage}", row["apn"], got == row[col], got, row[col])

    # The CDFI spreadsheets must list exactly the county tracts printed in the IRS notices.
    if oz_lists is not None:
        ref = json.loads(qoz_reference.read_text(encoding="utf-8"))
        for key in ("2018", "2027"):
            got = sorted(oz_lists.get(key, {}).get("tracts", []))
            exp = sorted(ref[key]["tracts"])
            score("oz_lists", key, got == exp, got, exp)

    # When CMBS records were collected, the parser must reproduce hand-read values from known filings.
    if cmbs_records:
        ref = json.loads(cmbs_reference.read_text(encoding="utf-8"))
        for exp in ref["records"]:
            got = next((r for r in cmbs_records if r["source_url"] == exp["source_url"]
                        and r.get("property_name") == exp["property_name"]), None)
            fields_ok = got is not None and all(
                (got.get(k) == v) for k, v in exp.items() if k not in ("source_url", "property_name"))
            score("cmbs_reference", exp["property_name"], fields_ok,
                  None if got is None else {k: got.get(k) for k in exp}, exp)

    # When the window holding a hand-read county sale was read, the parsed record must match it.
    if sales_data:
        ref = json.loads(sales_reference.read_text(encoding="utf-8"))
        read = [(w["start"], w["end"]) for w in sales_data.get("windows", [])]
        for exp in ref["records"]:
            if not any(a <= exp["sale_date"] <= b for a, b in read):
                continue
            got = next((r for r in sales_data["records"] if r["apn"] == exp["apn"]
                        and r["sale_date"] == exp["sale_date"]), None)
            ok = got is not None and all(got.get(k) == v for k, v in exp.items())
            score("sales_reference", exp["apn"], ok, None if got is None else {k: got.get(k) for k in exp}, exp)

    # Zillow values hand-read from the CSVs must still agree within tolerance (reported, not gated:
    # Zillow revises its smoothed indexes).
    if zillow_data:
        ref = json.loads(zillow_reference.read_text(encoding="utf-8"))
        tol = ref["tolerance_pct"] / 100
        for exp in ref["records"]:
            reg = zillow_data["regions"].get(exp["geo"], {}).get(exp["region"], {})
            series = dict((reg.get(exp["dataset"]) or {}).get("series", []))
            if exp["month"] not in series:
                continue
            got = series[exp["month"]]
            label = f"{exp['dataset']} {exp['region']} {exp['month']}"
            score("zillow_reference", label, abs(got - exp["value"]) <= tol * exp["value"], got, round(exp["value"], 2))

    # When City zoning was collected, hand-read parcels must carry the same zone and designation.
    if zoning_data:
        ref = json.loads(zoning_reference.read_text(encoding="utf-8"))
        for exp in ref["records"]:
            p = by_apn.get(exp["apn"])
            if p is None:
                continue
            got = {"z": p.get("z"), "gp": p.get("gp")}
            score("zoning_reference", exp["apn"], got == {"z": exp["z"], "gp": exp["gp"]}, got, {"z": exp["z"], "gp": exp["gp"]})

    # Geocoded records at hand-checked addresses must land in the tracts the Census Geocoder reports.
    if geocoded:
        ref = json.loads(geocode_reference.read_text(encoding="utf-8"))
        by_key = {g["key"]: g for g in geocoded if g.get("x") is not None}
        for exp in ref["records"]:
            g = by_key.get(exp["address"])
            if g is None:
                continue
            got = {k: (COUNTY_PREFIX + g[k]) if g.get(k) else None for k in ("t10", "t20")}
            score("geocode_reference", exp["address"], got == {"t10": exp["t10"], "t20": exp["t20"]}, got,
                  {"t10": exp["t10"], "t20": exp["t20"]})

    # The monthly CMBS parser must reproduce values hand-read from a known ABS-EE filing.
    if cmbs_monthly is not None:
        ref = json.loads(cmbs_monthly_reference.read_text(encoding="utf-8"))
        got = cmbs_monthly.get("reference")
        if got and got.get("accession") == ref["accession"] and got.get("property_name") == ref["property_name"]:
            sub = {k: got.get(k) for k in ref["expected"]}
            score("cmbs_monthly_reference", ref["property_name"], sub == ref["expected"], sub, ref["expected"])
        elif cmbs_monthly.get("reference_expected"):
            score("cmbs_monthly_reference", ref["property_name"], False, None, ref["expected"])

    for v in fields.values():
        v["match_rate"] = round(v["matched"] / v["compared"], 4) if v["compared"] else None

    with_acreage = [p for p in parcels if p.get("ac") and p.get("sf")]
    big_gap = [p for p in with_acreage if abs(p["ac"] * 43560 - p["sf"]) / p["sf"] > 0.10]
    return {
        "generated_at": now_iso(),
        "golden_file": "tests/golden_parcels.csv",
        "gated": list(GATED_FIELDS),   # checks that block publishing; the rest are reported only
        "tolerance_polygon_sqft": tolerance,
        "fields": fields,
        "consistency": {
            "parcels": len(parcels),
            "acreage_zero_or_missing": sum(1 for p in parcels if not p.get("ac")),
            "acreage_vs_polygon_gap_over_10pct": len(big_gap),
            "acreage_vs_polygon_compared": len(with_acreage),
            "missing_centroid": sum(1 for p in parcels if p.get("x") is None),
            "missing_land_use": sum(1 for p in parcels if not p.get("lu")),
            "missing_tract_2020": sum(1 for p in parcels if not p.get("t20")),
        },
    }


def build(out_dir: pathlib.Path, session: requests.Session | None = None, limit: int | None = None) -> dict:
    session = session or requests.Session()
    session.headers.setdefault("User-Agent", USER_AGENT)
    out_dir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    previous_meta = drift.fetch_previous(session, os.environ.get("LIVE_SITE_URL", drift.DEFAULT_SITE))

    t_parcels = now_iso()
    parcels = fetch_parcels(session, limit)
    if not parcels:
        raise RuntimeError("County parcel layer returned no parcels; refusing to publish an empty build")

    t_lu = now_iso()
    try:
        landuse = fetch_landuse(session, limit)
    except Exception as exc:  # noqa: BLE001 - land use is optional; keep building
        landuse = {}
        warnings.append(f"Land use layer unavailable: {exc}")
    for p in parcels:
        if p["a"] in landuse:
            p["lu"] = landuse[p["a"]]

    # City of Santa Barbara zoning by APN (optional; a failure is a warning). Zoning fields only (D-22).
    zoning_data, zoning_check = None, None
    try:
        zoning_data = city_zoning.fetch(session, fetch_all)
        for e in zoning_data["errors"]:
            warnings.append(f"City zoning: fell back past {e}")
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"City zoning unavailable: {exc}")
    if zoning_data:
        for p in parcels:
            p.update(zoning_data["parcels"].get(p["a"], {}))
        try:
            zoning_check = city_zoning.cross_check(session, fetch_all, zoning_data["parcels"])
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"City zoning cross-check (AUD layer) unavailable: {exc}")

    # Census tracts (2010 and 2020) and Opportunity Zone lists. Required: failures stop the build.
    tracts = {v: census_tracts.fetch_tracts(v, session) for v in ("2010", "2020")}
    for p in parcels:
        for v in ("2010", "2020"):
            g = census_tracts.assign_tract(p.get("x"), p.get("y"), tracts[v]["tracts"])
            if g:
                p[f"t{v[2:]}"] = g[len(COUNTY_PREFIX):]
    oz_lists = {k: qoz.fetch_list(k, session, COUNTY_PREFIX) for k in ("2018", "2027")}

    # Census ACS demographics by 2020 tract (needs the free key; optional, so a failure is a warning).
    acs_data = None
    key = os.environ.get("CENSUS_API_KEY", "").strip()
    if key:
        try:
            acs_data = acs.fetch_tracts(key, session)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Census ACS unavailable: {exc}")
    else:
        warnings.append("CENSUS_API_KEY not set; demographics skipped")

    # Comp database from GitHub Issue form submissions (optional; a failure is a warning).
    comps_out, comps_excluded = [], []
    repo = os.environ.get("GITHUB_REPOSITORY", "traycn/cre-research-app")
    try:
        issues = comps_src.fetch_issues(session, repo, os.environ.get("GITHUB_TOKEN") or None)
        comps_out, comps_excluded = comps_src.from_issues(issues)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Comp submissions unavailable: {exc}")
    by_apn = {p["a"]: p for p in parcels}
    for c in comps_out:
        p = by_apn.get(c["apn"])
        c["parcel"] = None if not p else {k: p.get(k) for k in ("s", "c", "ac", "sf", "lu", "x", "y", "t10", "t20")}
    (out_dir / "comps.json").write_text(json.dumps(comps_out, separators=(",", ":")), encoding="utf-8")

    # Recorded sales from the county assessor's Recent Sales search (optional; a failure is a warning).
    sales_data = None
    t_sales = now_iso()
    try:
        sales_data = sbc_sales.collect(session)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"County recorded sales unavailable: {exc}")
    sale_ids: dict[str, int] = {}
    for r in (sales_data or {}).get("records", []):
        base = f"sale-{r['apn']}-{r['sale_date']}"
        sale_ids[base] = sale_ids.get(base, 0) + 1
        r["id"] = base if sale_ids[base] == 1 else f"{base}-{sale_ids[base]}"  # same parcel, same day
        p = by_apn.get(r["apn"])
        r["parcel"] = None if not p else {k: p.get(k) for k in ("s", "c", "ac", "sf", "lu", "x", "y", "t10", "t20")}
        if p and p.get("sf") and r.get("est_sale_price"):
            r["price_per_land_sf_polygon"] = round(r["est_sale_price"] / p["sf"], 2)

    # Zillow Research market indexes (optional; context only, D-18).
    zillow_data = None
    try:
        zillow_data = zillow.collect(session)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Zillow Research data unavailable: {exc}")
    (out_dir / "zillow.json").write_text(json.dumps(zillow_data or {"unavailable": True}, separators=(",", ":")), encoding="utf-8")

    # CMBS loan records from SEC EDGAR (optional; failures are warnings). Run last: it sets the SEC User-Agent.
    cmbs_data = None
    try:
        cmbs_data = cmbs.collect(session)
        for e in cmbs_data["errors"]:
            warnings.append(f"CMBS filing not parsed: {e['url']} ({e['error']})")
    except Exception as exc:  # noqa: BLE001
        hint = "" if os.environ.get("SEC_USER_AGENT") else " (set the SEC_USER_AGENT secret to '<name or org> <contact email>'; SEC requires a contact)"
        warnings.append(f"SEC EDGAR unavailable: {exc}{hint}")
    by_situs: dict[str, list[str]] = {}
    for p in parcels:
        if p.get("s"):
            by_situs.setdefault(p["s"].upper(), []).append(p["a"])
    if cmbs_data:
        before = len(cmbs_data["records"])
        cmbs_data["records"] = cmbs.dedupe(cmbs_data["records"])
        cmbs_data["duplicates_merged"] = before - len(cmbs_data["records"])
    cmbs_monthly = None
    if cmbs_data and cmbs_data["records"]:
        try:
            cmbs_monthly = cmbs_abs.attach(session, cmbs_data["records"])
            for e in cmbs_monthly["errors"][:5]:
                warnings.append(f"CMBS monthly data: {e}")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"CMBS monthly data unavailable: {exc}")
    for r in (cmbs_data or {}).get("records", []):
        r["id"] = cmbs.record_id(r)
        key = cmbs.address_key(r.get("address"))
        apns = by_situs.get(key or "", [])
        r["address_key"] = key
        r["apn"] = apns[0] if len(apns) == 1 else None
        r["apn_candidates"] = apns if len(apns) > 1 else []
    sales_records = (sales_data or {}).get("records", [])

    # Federal leases (GSA IOLP) in the county (optional; D-27).
    gsa = None
    try:
        gsa = gsa_leases.collect(session)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"GSA lease inventory unavailable: {exc}")
    for i, r in enumerate((gsa or {}).get("records", [])):
        r["id"] = f"gsa-{r.get('lease_number') or r.get('location_code') or i}"
        apns = by_situs.get(cmbs.address_key(r.get("address")) or "", [])
        r["apn"] = apns[0] if len(apns) == 1 else None
        p = by_apn.get(r["apn"]) if r["apn"] else None
        r["parcel"] = None if not p else {k: p.get(k) for k in ("s", "c", "ac", "sf", "lu", "x", "y", "t10", "t20", "z")}

    # Coordinates, tracts and OZ status for records outside the South Coast parcel layer (D-24; optional).
    need = []
    for r in sales_records:
        if not r.get("parcel") and r.get("address"):
            need.append((r, (r["address"], *geocode.split_city_line(r.get("city_line")))))
    for r in (cmbs_data or {}).get("records", []):
        street = cmbs.address_key(r.get("address"))
        if not r.get("apn") and street:
            need.append((r, (street, r.get("city") or "", "CA", str(r.get("zip") or "")[:5])))
    for r in (gsa or {}).get("records", []):
        if not r.get("parcel") and r.get("address"):
            need.append((r, (r["address"], r.get("city") or "", "CA", r.get("zip") or "")))
    geocoded, geo_stats = [], None
    if need:
        try:
            res = geocode.geocode(session, [a for _, a in need])
            oz_sets = {k: set(v["tracts"]) for k, v in oz_lists.items()}
            for r, a in need:
                k = geocode.key(*a)
                g = res.get(k, {})
                if "x" not in g:
                    r["geo"] = {"match": g.get("match", "No_Match"), "key": k}
                    continue
                full10 = census_tracts.assign_tract(g["x"], g["y"], tracts["2010"]["tracts"])
                full20 = census_tracts.assign_tract(g["x"], g["y"], tracts["2020"]["tracts"])
                t10 = full10[len(COUNTY_PREFIX):] if full10 else None   # same 6-digit form as parcels
                t20 = full20[len(COUNTY_PREFIX):] if full20 else None
                r["geo"] = {"key": k, "x": g["x"], "y": g["y"], "match": g["match"], "matched_address": g["matched_address"],
                            "t10": t10, "t20": t20, "oz_2018": full10 in oz_sets.get("2018", set()) if full10 else None,
                            "oz_2027": full20 in oz_sets.get("2027", set()) if full20 else None,
                            "source": "US Census Geocoder (" + geocode.BENCHMARK + ")", "check_url": geocode.oneline_url(*a)}
                geocoded.append(r["geo"])
            geo_stats = {"requested": len(need), "matched": len(geocoded),
                         "unmatched": [r["geo"]["key"] for r, _ in need if r.get("geo") and "x" not in r["geo"]][:25],
                         "source": geocode.BATCH_URL}
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Census Geocoder unavailable: {exc}")
    repeat_links = linking.link_repeat_sales(sales_records)
    loan_links = linking.link_sales_cmbs(sales_records, (cmbs_data or {}).get("records", []))
    (out_dir / "sales.json").write_text(json.dumps(sales_records, separators=(",", ":")), encoding="utf-8")
    (out_dir / "leases_gsa.json").write_text(json.dumps((gsa or {}).get("records", []), separators=(",", ":")), encoding="utf-8")
    (out_dir / "cmbs.json").write_text(json.dumps((cmbs_data or {}).get("records", []), separators=(",", ":")), encoding="utf-8")

    parcels.sort(key=lambda p: p["a"])
    (out_dir / "parcels.json").write_text(json.dumps(parcels, separators=(",", ":")), encoding="utf-8")

    meta = {
        "generated_at": now_iso(),
        "county": "Santa Barbara County, CA (FIPS 06083)",
        "coverage": "South Coast (Gaviota to Montecito). North county and Carpinteria are not in the county GIS parcel layer yet.",
        "parcel_count": len(parcels),
        "field_key": FIELD_KEY,
        "sources": [
            {"name": "Santa Barbara County Assessor GIS parcel layer", "url": PARCEL_LAYER,
             "retrieved_at": t_parcels, "rows": len(parcels),
             "fields": ["a", "s", "c", "ac", "sf", "x", "y"]},
            {"name": "Santa Barbara County assessor parcels (public layer, land use)", "url": LANDUSE_LAYER,
             "retrieved_at": t_lu, "rows": len(landuse), "fields": ["lu"]},
        ],
        "tracts": {v: {"source": tracts[v]["source_url"], "retrieved_at": tracts[v]["retrieved_at"],
                       "count": len(tracts[v]["tracts"])} for v in tracts},
        "oz": {k: {"label": o["label"], "period": o["period"], "tract_vintage": o["tract_vintage"],
                   "tracts": [x[len(COUNTY_PREFIX):] for x in o["tracts"]], "source_list": o["url"],
                   "source_notice": o["notice"], "notice_name": o["notice_name"], "retrieved_at": o["retrieved_at"]}
               for k, o in oz_lists.items()},
        "oz_transition_notice": qoz.TRANSITION_NOTICE,
        "cmbs": None if cmbs_data is None else {
            "records": len(cmbs_data["records"]), "filings_searched": cmbs_data["filings_searched"],
            "matched_to_parcel": sum(1 for r in cmbs_data["records"] if r.get("apn")),
            "duplicates_merged": cmbs_data.get("duplicates_merged", 0),
            "monthly": None if cmbs_monthly is None else {k: v for k, v in cmbs_monthly.items() if k != "reference"},
            "queries": cmbs_data["queries"], "retrieved_at": cmbs_data["retrieved_at"],
            "source": "SEC EDGAR full-text search, CMBS Annex A-1 (FWP/424B2/424B5/424H)",
            "note": "UW NOI / appraised value is lender underwriting at securitization, not a sale cap rate."},
        "zoning": None if zoning_data is None else {
            "source": zoning_data["source"], "fields_requested": zoning_data["fields"],
            "retrieved_at": zoning_data["retrieved_at"], "zoned_parcels": len(zoning_data["parcels"]),
            "matched_to_parcels": sum(1 for p in parcels if p.get("z")),
            "cross_check": zoning_check,
            "note": "City of Santa Barbara only. Unincorporated county zoning isn't published as a public data service."},
        "geocode": geo_stats,
        "gsa_leases": None if gsa is None else {
            "source": gsa["source_url"], "release": gsa["release"], "retrieved_at": gsa["retrieved_at"],
            "records": len(gsa["records"]), "with_rent": sum(1 for r in gsa["records"] if r.get("rent_per_rsf")),
            "has_annual_rent": gsa["has_annual_rent"], "columns_found": gsa["columns_found"],
            "note": "Federal leases administered by GSA. Rent per RSF appears only if the release includes an annual rent column."},
        "sales": None if sales_data is None else {
            "records": len(sales_data["records"]),
            "arms_length": sum(1 for r in sales_data["records"] if r["arms_length"]),
            "matched_to_parcel": sum(1 for r in sales_data["records"] if r.get("parcel")),
            "rows_read": sales_data["rows_read"], "years": sales_data["years"], "windows": sales_data["windows"],
            "uses": sorted(sbc_sales.INCOME_USES), "source": sales_data["source_url"], "retrieved_at": t_sales,
            "price_basis": sales_data["price_basis"],
            "repeat_sales_linked": repeat_links, "cmbs_links": loan_links,
            "note": "County search covers residential uses only; office, retail and industrial sales are not published there."},
        "zillow": None if zillow_data is None else {
            "attribution": zillow_data["attribution"], "source_page": zillow_data["source_page"],
            "terms": zillow_data["terms"], "files": zillow_data["files"],
            "regions": {g: len(v) for g, v in zillow_data["regions"].items()},
            "note": zillow_data["note"]},
        "comps": {"source": f"https://github.com/{repo}/issues?q=label%3Acomp", "count": len(comps_out),
                  "verified": sum(1 for c in comps_out if c["verified"]), "excluded": comps_excluded,
                  "form": f"https://github.com/{repo}/issues/new?template=comp-submission.yml"},
        "acs": None if acs_data is None else {k: acs_data[k] for k in
                                               ("year", "survey", "source_url", "retrieved_at", "county", "tracts")},
        "live_in_browser": {
            "parcel_outline": "County GIS parcel layer, queried when a parcel is opened",
            "flood_zone": "FEMA National Flood Hazard Layer, queried at the parcel centroid when a parcel is opened",
            "assessor_record": "Link to sbcassessor.com detail page (that site does not allow browser data requests)",
        },
        "warnings": warnings,
    }
    meta["drift"] = drift.compare(previous_meta, meta)
    for c in meta["drift"]["checks"]:
        if c["level"] == "warning":
            warnings.append(f"Drift: {c['metric']} fell from {c['previous']} to {c['current']} ({c['change_pct']}%) since the live build")
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    quality = quality_report(parcels, oz_lists=oz_lists, cmbs_records=(cmbs_data or {}).get("records"),
                             sales_data=sales_data, zillow_data=zillow_data, zoning_data=zoning_data,
                             geocoded=geocoded, cmbs_monthly=cmbs_monthly)
    quality["acs"] = acs_check(parcels, acs_data)
    (out_dir / "quality.json").write_text(json.dumps(quality, indent=2), encoding="utf-8")
    return {"meta": meta, "quality": quality}


def acs_check(parcels: list[dict], acs_data: dict | None) -> dict | None:
    """Consistency checks on the ACS pull (reported, not gated)."""
    if not acs_data:
        return None
    tr = acs_data["tracts"]
    tract_pop = sum(v["population"] or 0 for v in tr.values())
    county_pop = acs_data["county"].get("population") or 0
    with_t20 = [p for p in parcels if p.get("t20")]
    covered = sum(1 for p in with_t20 if (tr.get(p["t20"]) or {}).get("population") is not None)
    return {
        "survey": acs_data["survey"],
        "tracts": len(tr),
        "tract_population_sum": tract_pop,
        "county_population": county_pop,
        "sum_vs_county_pct_diff": round(100 * (tract_pop - county_pop) / county_pop, 2) if county_pop else None,
        "parcels_with_tract_demographics": covered,
        "parcels_with_tract": len(with_t20),
    }


# Fields that must match every hand-verified golden parcel before a build may publish.
# land_use is reported but not gated: its layer is optional and can be down.
GATED_FIELDS = ("present_in_build", "situs1", "polygon_sqft", "tract_2010", "tract_2020", "oz_lists", "cmbs_reference",
                "sales_reference", "zoning_reference", "geocode_reference", "cmbs_monthly_reference")


def gate_failures(quality: dict) -> list[str]:
    """Return human-readable reasons the build must not publish (empty = OK)."""
    reasons = []
    for name in GATED_FIELDS:
        f = quality["fields"][name]
        if f["compared"] and f["matched"] < f["compared"]:
            reasons.append(f"{name}: {f['matched']}/{f['compared']} matched; mismatches: {f['mismatches']}")
    return reasons


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="site/data", type=pathlib.Path)
    ap.add_argument("--limit", type=int, default=None, help="max rows per source (testing only; skips the quality gate)")
    args = ap.parse_args(argv)
    result = build(args.out, limit=args.limit)
    m, q = result["meta"], result["quality"]
    print(f"parcels: {m['parcel_count']}  warnings: {len(m['warnings'])}")
    for name, f in q["fields"].items():
        print(f"  {name}: {f['matched']}/{f['compared']}")
    for w in m["warnings"]:
        print(f"::warning::{w}")
    failures = [] if args.limit else gate_failures(q) + [
        f"drift: {c['metric']} fell from {c['previous']} to {c['current']} ({c['change_pct']}%)"
        for c in m.get("drift", {}).get("checks", []) if c["level"] == "gate"]
    for r in failures:
        print(f"::error::Quality gate: {r}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
