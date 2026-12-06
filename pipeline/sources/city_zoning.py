"""City of Santa Barbara zoning and general-plan designation by APN.

Source (build only; the server doesn't allow browser requests): the county assessor parcel master
the City keeps on its GIS portal for its permit system (Accela), which carries the City's zoning
(`zone`), General Plan / Local Coastal Plan land-use designation (`luDesignations`) and coastal-zone
flag (`czJurisdiction`). Parcels outside the City have "-".

PRIVACY: that layer also holds owner names and mailing addresses. This adapter requests only the
fields in OUT_FIELDS (never `*`), and nothing else from the layer is stored or published (D-21, D-22).

Cross-check: the City's AUD Multi-Unit Analysis layer (ArcGIS Online) also carries `Zone` for most
City parcels; the build reports how often the two agree (not gated).

Unincorporated county zoning (County Planning & Development) isn't published as a public data
service, so parcels outside the City show no zoning.
"""
from __future__ import annotations

import datetime as dt

PORTAL = "https://gisportal.santabarbaraca.gov/hosting/rest/services/"
# Newest first; the City renames this service when it refreshes it, so fall back to older copies.
LAYERS = [PORTAL + "AccelaParcelMasterTestOct2026/MapServer/1",
          PORTAL + "AccelaParcelMasterTEST/MapServer/1"]
AUD_LAYER = ("https://services3.arcgis.com/hMpg7vsYb74pEKjX/ArcGIS/rest/services/"
             "AUD_Multi_Unit_Analysis_Parcels/FeatureServer/0")
WANTED = ("apn", "zone", "ludesignations", "czjurisdiction", "majortransit")
FORBIDDEN = ("owner", "mail", "mzip", "maddress", "contact")   # never request these
TIMEOUT = 60


def _blank(v) -> bool:
    return v is None or str(v).strip() in ("", "-")


def out_fields(layer_fields: list[str]) -> dict[str, str]:
    """Map our names to the layer's actual field names (case differs between copies). Only WANTED."""
    by_lower = {f.lower(): f for f in layer_fields}
    m = {w: by_lower[w] for w in WANTED if w in by_lower}
    if "apn" not in m or "zone" not in m:
        raise RuntimeError(f"Zoning layer lacks APN/zone fields: {sorted(by_lower)[:20]}")
    assert not any(bad in f.lower() for f in m.values() for bad in FORBIDDEN)
    return m


def fetch(session, fetch_all) -> dict:
    """{apn: {"z": zone, "gp": general plan, "cz": True if coastal zone}} for City-zoned parcels."""
    errors = []
    for url in LAYERS:
        try:
            meta = session.get(url, params={"f": "json"}, timeout=TIMEOUT)
            meta.raise_for_status()
            info = meta.json()
            if "error" in info:
                raise RuntimeError(info["error"])
            m = out_fields([f["name"] for f in info.get("fields", [])])
            where = f"{m['zone']} <> '-' AND {m['zone']} IS NOT NULL"
            feats = fetch_all(url + "/query", {"where": where, "outFields": ",".join(m.values()),
                                               "returnGeometry": "false", "orderByFields": m["apn"]}, session)
            out = {}
            for f in feats:
                a = f.get("attributes", {})
                apn, zone = (a.get(m["apn"]) or "").strip(), (a.get(m["zone"]) or "").strip()
                if not apn or _blank(zone):
                    continue
                rec = {"z": zone}
                gp = a.get(m.get("ludesignations", ""), None)
                if not _blank(gp):
                    rec["gp"] = gp.strip()
                if str(a.get(m.get("czjurisdiction", ""), "")).strip().lower() == "yes":
                    rec["cz"] = True
                if str(a.get(m.get("majortransit", ""), "")).strip().lower() == "yes":
                    rec["mt"] = True
                out[apn] = rec
            if not out:
                raise RuntimeError("no zoned parcels returned")
            return {"source": url, "fields": list(m.values()), "parcels": out, "errors": errors,
                    "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        except Exception as exc:  # noqa: BLE001 - try the next copy
            errors.append(f"{url}: {exc}")
    raise RuntimeError("; ".join(errors))


def cross_check(session, fetch_all, zoning: dict[str, dict]) -> dict:
    """Compare zone codes with the City's AUD layer for APNs present in both (reported, not gated)."""
    feats = fetch_all(AUD_LAYER + "/query", {"where": "1=1", "outFields": "APN,Zone", "returnGeometry": "false",
                                             "orderByFields": "OBJECTID"}, session)
    compared = matched = 0
    mismatches = []
    for f in feats:
        a = f.get("attributes", {})
        apn, z = (a.get("APN") or "").strip(), (a.get("Zone") or "").strip()
        if apn in zoning and not _blank(z):
            compared += 1
            if z == zoning[apn]["z"]:
                matched += 1
            elif len(mismatches) < 20:
                mismatches.append({"apn": apn, "parcel_master": zoning[apn]["z"], "aud": z})
    return {"source": AUD_LAYER, "compared": compared, "matched": matched,
            "match_rate": round(matched / compared, 4) if compared else None, "mismatches": mismatches}
