"""Santa Barbara County assessor parcel layer (ArcGIS REST).

Source: Santa Barbara County Clerk-Recorder-Assessor Mapping Department.
Gives APN, situs address, assessor acreage and the parcel polygon area.
It has no owner names: the county publishes parcels without owners.
"""
from __future__ import annotations

import datetime as dt
import re

import requests

LAYER_URL = (
    "https://services3.arcgis.com/hMpg7vsYb74pEKjX/ArcGIS/rest/services/"
    "ParcelBaseMap/FeatureServer/0/query"
)
SQFT_PER_ACRE = 43_560
APN_PATTERN = re.compile(r"^\d{3}-\d{3}-\d{3}$")
TIMEOUT = 30


def normalize_apn(apn: str) -> str:
    """Return the APN as NNN-NNN-NNN (the format this layer stores)."""
    digits = re.sub(r"\D", "", apn or "")
    if len(digits) != 9:
        raise ValueError(f"Not a 9-digit Santa Barbara County APN: {apn!r}")
    return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"


def fetch_parcel(apn: str, session: requests.Session | None = None) -> dict:
    """Fetch one parcel by APN. Returns raw values plus provenance."""
    apn_n = normalize_apn(apn)
    params = {
        "where": f"APN='{apn_n}'",
        "outFields": "APN,Situs1,Situs2,Acreage,Shape__Area",
        "returnGeometry": "true",
        "returnCentroid": "true",
        "outSR": "4326",
        "f": "json",
    }
    http = session or requests
    resp = http.get(LAYER_URL, params=params, timeout=TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()
    if "error" in payload:
        raise RuntimeError(f"ArcGIS error for {apn_n}: {payload['error']}")
    features = payload.get("features", [])
    if not features:
        raise LookupError(f"APN {apn_n} not found in county parcel layer")

    attrs = features[0]["attributes"]
    if attrs.get("APN") != apn_n:  # guard against a different parcel coming back
        raise RuntimeError(f"Asked for {apn_n}, got {attrs.get('APN')}")

    centroid = features[0].get("centroid") or {}
    acreage = attrs.get("Acreage")
    # Shape__Area is in the layer's native units (US feet, State Plane CA V).
    # Area is not projection-invariant in EPSG:4326, so we read the native field.
    return {
        "fips": "06083",
        "apn": attrs["APN"],
        "situs1": (attrs.get("Situs1") or "").strip(),
        "situs2": (attrs.get("Situs2") or "").strip(),
        "assessor_acreage": acreage,
        "assessor_acreage_sqft": round(acreage * SQFT_PER_ACRE) if acreage else None,
        "polygon_sqft": round(attrs["Shape__Area"]) if attrs.get("Shape__Area") else None,
        "centroid_lon": centroid.get("x"),
        "centroid_lat": centroid.get("y"),
        "source_url": resp.url,
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
