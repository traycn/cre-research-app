"""Compare this build with the live site's previous build and flag sharp drops (D-23).

A broken feed usually shows up as a source suddenly returning far fewer rows. The build fetches the
live meta.json, compares record counts per source, and:
- refuses to publish (gate) if the parcel count drops more than PARCEL_GATE_PCT;
- warns if any other source drops more than WARN_PCT, or goes from some records to none.
If the live site can't be read (first deploy, outage), drift is skipped with a note.
"""
from __future__ import annotations

PARCEL_GATE_PCT = 5.0
WARN_PCT = 20.0
DEFAULT_SITE = "https://traycn.github.io/cre-research-app/"


def _get(d, *path):
    for p in path:
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


METRICS = {
    "parcels": lambda m: m.get("parcel_count"),
    "sales_records": lambda m: _get(m, "sales", "records"),
    "sales_arms_length": lambda m: _get(m, "sales", "arms_length"),
    "cmbs_records": lambda m: _get(m, "cmbs", "records"),
    "zoned_parcels": lambda m: _get(m, "zoning", "zoned_parcels"),
    "zillow_zip_regions": lambda m: _get(m, "zillow", "regions", "zip"),
    "acs_tracts": lambda m: len(_get(m, "acs", "tracts") or {}) or None,
    "oz_2027_tracts": lambda m: len(_get(m, "oz", "2027", "tracts") or []) or None,
}


def fetch_previous(session, site: str = DEFAULT_SITE) -> dict | None:
    try:
        r = session.get(site.rstrip("/") + "/data/meta.json", timeout=30)
        if getattr(r, "status_code", 200) != 200:
            return None
        return r.json()
    except Exception:  # noqa: BLE001 - drift is advisory when the live site can't be read
        return None


def compare(previous: dict | None, current: dict) -> dict:
    if not previous:
        return {"compared_to": None, "checks": [], "note": "Live site not readable; drift not checked."}
    checks = []
    for name, fn in METRICS.items():
        prev, cur = fn(previous), fn(current)
        if not prev:
            continue
        cur = cur or 0
        change = round(100 * (cur - prev) / prev, 1)
        level = "ok"
        if name == "parcels" and change < -PARCEL_GATE_PCT:
            level = "gate"
        elif cur == 0 or change < -WARN_PCT:
            level = "warning"
        checks.append({"metric": name, "previous": prev, "current": cur, "change_pct": change, "level": level})
    return {"compared_to": previous.get("generated_at"), "checks": checks}
