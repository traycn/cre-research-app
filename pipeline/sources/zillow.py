"""Zillow Research market indexes (ZORI rents, ZHVI home values) for Santa Barbara County.

Source page: https://www.zillow.com/research/data/ (CSV files on files.zillowstatic.com, updated
monthly around the 16th). Zillow's terms for this data: "free for public use ... Proper and clear
attribution of all data to Zillow is required." These are Zillow's modeled indexes, not records
and not comps; the app shows them as market context only (D-18).

- ZORI (Zillow Observed Rent Index): typical observed market rent, $/month, smoothed.
  All homes + multifamily by ZIP, city, county and metro; multifamily-only by metro.
- ZHVI (Zillow Home Value Index): typical home value (35th-65th percentile), all homes mid-tier,
  smoothed and seasonally adjusted, by ZIP, city, county and metro. Zillow asks that it be called
  the "typical home value", not the median.

The large national files are streamed and filtered to the county; the filtered rows are cached
with the file's Last-Modified header, so a nightly build only re-downloads after Zillow updates.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import os
import pathlib
import re

BASE = "https://files.zillowstatic.com/research/public_csvs/"
SOURCE_PAGE = "https://www.zillow.com/research/data/"
ATTRIBUTION = "Data: Zillow Research (zillow.com/research/data). ZORI and ZHVI are Zillow's modeled indexes."
TIMEOUT = 300
CACHE = pathlib.Path(os.environ.get("ZILLOW_CACHE_DIR", ".cache/zillow"))
SERIES_MONTHS = 120
METRO_NAME = "Santa Maria, CA"   # Zillow's name for the Santa Maria-Santa Barbara MSA (all of the county)
COUNTY_NAME = "Santa Barbara County"

DATASETS = {
    "zori_all": {
        "label": "Typical observed market rent, all homes + multifamily (ZORI, smoothed), $/month",
        "unit": "$/month",
        "files": {"zip": "zori/Zip_zori_uc_sfrcondomfr_sm_month.csv",
                  "city": "zori/City_zori_uc_sfrcondomfr_sm_month.csv",
                  "county": "zori/County_zori_uc_sfrcondomfr_sm_month.csv",
                  "metro": "zori/Metro_zori_uc_sfrcondomfr_sm_month.csv"},
    },
    "zori_mf": {
        "label": "Typical observed market rent, multifamily residences (ZORI, smoothed), $/month; metro only",
        "unit": "$/month",
        "files": {"metro": "zori/Metro_zori_uc_mfr_sm_month.csv"},
    },
    "zhvi": {
        "label": "Typical home value, all homes mid-tier (ZHVI, smoothed, seasonally adjusted), $",
        "unit": "$",
        "files": {"zip": "zhvi/Zip_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
                  "city": "zhvi/City_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
                  "county": "zhvi/County_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv",
                  "metro": "zhvi/Metro_zhvi_uc_sfrcondo_tier_0.33_0.67_sm_sa_month.csv"},
    },
}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def in_county(geo: str, row: dict) -> bool:
    if geo in ("zip", "city"):
        return row.get("State") == "CA" and row.get("CountyName") == COUNTY_NAME
    if geo == "county":
        return row.get("StateCodeFIPS") == "06" and row.get("MunicipalCodeFIPS") == "083"
    if geo == "metro":
        return row.get("RegionName") == METRO_NAME
    raise ValueError(geo)


def filter_lines(lines, geo: str) -> list[dict]:
    """Parse CSV lines (header first) and keep the county's rows as dicts."""
    reader = csv.reader(lines)
    header = next(reader)
    if "RegionName" not in header or not any(DATE.match(h) for h in header):
        raise ValueError(f"Unexpected Zillow CSV header: {header[:10]}")
    out = []
    for cells in reader:
        if not cells:
            continue
        row = dict(zip(header, cells))
        if in_county(geo, row):
            out.append(row)
    return out


def summarize(row: dict, unit: str) -> dict:
    """Latest value, 1-year and 5-year change, and the last 10 years of the monthly series."""
    months = sorted(k for k in row if DATE.match(k) and row[k] not in ("", None))
    if not months:
        return {"latest": None}
    vals = {m: float(row[m]) for m in months}
    latest_m = months[-1]
    nd = 0 if unit == "$" else 2

    def ago(years):
        y, mth = int(latest_m[:4]) - years, latest_m[5:7]
        m = next((k for k in months if k.startswith(f"{y}-{mth}")), None)
        return vals[m] if m else None

    def pct(old):
        return round(100 * (vals[latest_m] - old) / old, 1) if old else None

    return {
        "latest": round(vals[latest_m], nd),
        "latest_raw": row[latest_m],
        "month": latest_m[:7],
        "yoy_pct": pct(ago(1)),
        "five_yr_pct": pct(ago(5)),
        "series": [[m[:7], round(vals[m], nd)] for m in months[-SERIES_MONTHS:]],
    }


def fetch_file(session, path: str, geo: str) -> dict:
    """Filtered rows for one file, re-downloaded only when Zillow's Last-Modified changes."""
    url = BASE + path
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / (path.replace("/", "__") + ".json")
    head = session.head(url, timeout=60, allow_redirects=True)
    head.raise_for_status()
    lm = head.headers.get("Last-Modified")
    if cache.exists():
        blob = json.loads(cache.read_text(encoding="utf-8"))
        if lm and blob.get("last_modified") == lm:
            return {**blob, "cached": True}
    r = session.get(url, stream=True, timeout=TIMEOUT)
    r.raise_for_status()
    # Zillow serves the CSVs without a charset, so requests yields bytes: decode explicitly.
    lines = (x.decode("utf-8-sig") if isinstance(x, bytes) else x for x in r.iter_lines())
    rows = filter_lines(lines, geo)
    if not rows:
        raise RuntimeError(f"No Santa Barbara County rows in {url}")
    blob = {"url": url, "last_modified": lm or r.headers.get("Last-Modified"),
            "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "rows": rows}
    cache.write_text(json.dumps(blob), encoding="utf-8")
    return {**blob, "cached": False}


def collect(session) -> dict:
    regions: dict[str, dict] = {"zip": {}, "city": {}, "county": {}, "metro": {}}
    files = []
    for key, ds in DATASETS.items():
        for geo, path in ds["files"].items():
            blob = fetch_file(session, path, geo)
            files.append({"dataset": key, "geo": geo, "url": blob["url"], "last_modified": blob["last_modified"],
                          "retrieved_at": blob["retrieved_at"], "rows": len(blob["rows"]), "cached": blob["cached"]})
            for row in blob["rows"]:
                name = row["RegionName"]
                reg = regions[geo].setdefault(name, {"name": name})
                if geo == "zip" and row.get("City"):
                    reg["city"] = row["City"]
                reg[key] = summarize(row, ds["unit"])
    return {
        "attribution": ATTRIBUTION,
        "source_page": SOURCE_PAGE,
        "terms": "Free for public use with clear attribution to Zillow (zillowgroup.com/developers/api/public-data/real-estate-metrics).",
        "note": "Modeled market indexes for context, not comps. ZORI multifamily is published for the metro only.",
        "datasets": {k: {"label": v["label"], "unit": v["unit"]} for k, v in DATASETS.items()},
        "files": files,
        "regions": regions,
    }


def zip_of(city_line: str | None) -> str | None:
    m = re.search(r"\b(9\d{4})(?:-\d{4})?\s*$", city_line or "")
    return m.group(1) if m else None
