"""FEMA National Flood Hazard Layer (NFHL), flood hazard zones (layer 28).

Point-in-polygon lookup. Sending the point as JSON geometry proved more
reliable than the "lon,lat" shorthand, which returned a 500 error once.
"""
from __future__ import annotations

import datetime as dt
import json

import requests

LAYER_URL = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"
TIMEOUT = 60


def flood_zone(lon: float, lat: float, session: requests.Session | None = None) -> dict:
    geometry = {"x": lon, "y": lat, "spatialReference": {"wkid": 4326}}
    params = {
        "geometry": json.dumps(geometry),
        "geometryType": "esriGeometryPoint",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "FLD_ZONE,ZONE_SUBTY,SFHA_TF",
        "returnGeometry": "false",
        "f": "json",
    }
    http = session or requests
    resp = http.get(LAYER_URL, params=params, timeout=TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()
    if "error" in payload:
        raise RuntimeError(f"FEMA NFHL error: {payload['error']}")
    features = payload.get("features", [])
    attrs = features[0]["attributes"] if features else {}
    return {
        "fld_zone": attrs.get("FLD_ZONE"),
        "zone_subtype": attrs.get("ZONE_SUBTY"),
        "in_sfha": attrs.get("SFHA_TF") == "T" if attrs else None,
        "source_url": resp.url,
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
