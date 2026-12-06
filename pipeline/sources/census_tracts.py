"""Census tract boundaries (Census Bureau TIGERweb) and point-in-tract lookup.

The 2018 Opportunity Zones were designated on 2010 census tracts; the zones
effective 2027-01-01 use 2020 tracts. Both vintages are fetched for the county
and every parcel centroid is assigned to one tract in each.
"""
from __future__ import annotations

import datetime as dt

import requests

TIGER_LAYERS = {
    "2010": "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Census2010/MapServer/14/query",
    "2020": "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Census2020/MapServer/6/query",
}
TIMEOUT = 120


def fetch_tracts(vintage: str, session: requests.Session, state: str = "06", county: str = "083") -> dict:
    url = TIGER_LAYERS[vintage]
    params = {
        "where": f"STATE='{state}' AND COUNTY='{county}'",
        "outFields": "GEOID",
        "returnGeometry": "true",
        "outSR": "4326",
        "geometryPrecision": "6",
        "f": "json",
    }
    resp = session.get(url, params=params, timeout=TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()
    if "error" in payload:
        raise RuntimeError(f"TIGERweb {vintage}: {payload['error']}")
    tracts = []
    for f in payload.get("features", []):
        rings = (f.get("geometry") or {}).get("rings") or []
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        if not xs:
            continue
        tracts.append({"geoid": f["attributes"]["GEOID"], "rings": rings, "bbox": (min(xs), min(ys), max(xs), max(ys))})
    if not tracts:
        raise RuntimeError(f"TIGERweb {vintage}: no tracts returned for {state}{county}")
    return {"vintage": vintage, "source_url": resp.url, "tracts": tracts,
            "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}


def _in_rings(x: float, y: float, rings: list) -> bool:
    """Even-odd ray casting across all rings (handles holes and multipart polygons)."""
    inside = False
    for ring in rings:
        n = len(ring)
        j = n - 1
        for i in range(n):
            xi, yi = ring[i][0], ring[i][1]
            xj, yj = ring[j][0], ring[j][1]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                inside = not inside
            j = i
    return inside


def assign_tract(x: float | None, y: float | None, tracts: list[dict]) -> str | None:
    if x is None or y is None:
        return None
    for t in tracts:
        x0, y0, x1, y1 = t["bbox"]
        if x0 <= x <= x1 and y0 <= y <= y1 and _in_rings(x, y, t["rings"]):
            return t["geoid"]
    return None
