"""Census Geocoder: coordinates for records whose parcel isn't in the South Coast GIS layer (D-24).

Source: https://geocoding.geo.census.gov/geocoder/locations/addressbatch (US Census Bureau, free,
up to 10,000 addresses per request). Coordinates feed the same TIGER tract polygons the build already
uses, giving 2010/2020 tracts, Opportunity Zone status and ACS demographics for north county sales
and CMBS properties. Results (matches and misses) are cached by normalized address; misses are
retried after RETRY_MISS_DAYS.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import os
import pathlib
import re

BATCH_URL = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
ONELINE_URL = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
BENCHMARK = "Public_AR_Current"
CACHE = pathlib.Path(os.environ.get("GEOCODE_CACHE", ".cache/geocode.json"))
MAX_BATCH = 9000
RETRY_MISS_DAYS = 90
TIMEOUT = 600


def split_city_line(city_line: str | None) -> tuple[str, str, str]:
    """'SANTA MARIA, CA 93454' -> ('SANTA MARIA', 'CA', '93454')."""
    m = re.match(r"\s*(.*?),?\s+([A-Z]{2})\s+(\d{5})(?:-\d{4})?\s*$", city_line or "")
    if m:
        return m.group(1).strip(" ,"), m.group(2), m.group(3)
    return (city_line or "").strip(), "CA", ""


def key(street: str, city: str, state: str, zip_: str) -> str:
    return re.sub(r"\s+", " ", f"{street}, {city}, {state} {zip_}".upper()).strip()


def parse_batch_response(text: str) -> dict[str, dict]:
    """Batch CSV -> {id: {x, y, match, matched_address}} (misses: {match: 'No_Match'})."""
    out = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 3:
            continue
        rid, status = row[0], row[2]
        if status == "Match" and len(row) >= 6:
            lon, lat = (float(v) for v in row[5].split(","))
            out[rid] = {"x": round(lon, 6), "y": round(lat, 6), "match": row[3], "matched_address": row[4]}
        else:
            out[rid] = {"match": status or "No_Match"}
    return out


def geocode(session, addresses: list[tuple[str, str, str, str]], today: dt.date | None = None) -> dict[str, dict]:
    """{key: result} for (street, city, state, zip) tuples; uses and updates the cache."""
    today = today or dt.date.today()
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    todo = {}
    for a in addresses:
        k = key(*a)
        hit = cache.get(k)
        stale_miss = hit and "x" not in hit and (today - dt.date.fromisoformat(hit["checked"])).days >= RETRY_MISS_DAYS
        if (not hit or stale_miss) and a[0].strip():
            todo[k] = a
    keys = list(todo)
    for i in range(0, len(keys), MAX_BATCH):
        chunk = keys[i:i + MAX_BATCH]
        buf = io.StringIO()
        w = csv.writer(buf)
        for n, k in enumerate(chunk):
            w.writerow([n, *todo[k]])
        r = session.post(BATCH_URL, data={"benchmark": BENCHMARK},
                         files={"addressFile": ("addresses.csv", buf.getvalue(), "text/csv")}, timeout=TIMEOUT)
        r.raise_for_status()
        res = parse_batch_response(r.text)
        for n, k in enumerate(chunk):
            cache[k] = {**res.get(str(n), {"match": "No_Match"}), "checked": today.isoformat()}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache), encoding="utf-8")
    return {key(*a): cache.get(key(*a), {"match": "No_Match"}) for a in addresses}


def oneline_url(street: str, city: str, state: str, zip_: str) -> str:
    from urllib.parse import urlencode
    return ONELINE_URL + "?" + urlencode({"address": f"{street}, {city}, {state} {zip_}", "benchmark": BENCHMARK, "format": "json"})
