"""Census American Community Survey (ACS) 5-year estimates by 2020 census tract.

One request covers every tract in the county. The newest available 5-year
release is used (tries YEARS in order). Requires a free API key in the
CENSUS_API_KEY environment variable; the key is never written to outputs.
"""
from __future__ import annotations

import datetime as dt

import requests

YEARS = (2025, 2024, 2023)
TIMEOUT = 60
VARIABLES = {
    "B01003_001E": "population",
    "B19013_001E": "median_household_income",
    "B01002_001E": "median_age",
    "B25002_001E": "housing_units",
    "B25002_003E": "vacant_units",
    "B25003_001E": "occupied_units",
    "B25003_003E": "renter_occupied",
    "B23025_003E": "civilian_labor_force",
    "B23025_005E": "unemployed",
}


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x < 0 else x  # ACS uses large negative sentinels for "not available"


def _derive(raw: dict) -> dict:
    def pct(a, b):
        return round(100 * a / b, 1) if a is not None and b else None
    return {
        "population": int(raw["population"]) if raw.get("population") is not None else None,
        "median_household_income": int(raw["median_household_income"]) if raw.get("median_household_income") is not None else None,
        "median_age": raw.get("median_age"),
        "housing_units": int(raw["housing_units"]) if raw.get("housing_units") is not None else None,
        "vacancy_pct": pct(raw.get("vacant_units"), raw.get("housing_units")),
        "renter_pct": pct(raw.get("renter_occupied"), raw.get("occupied_units")),
        "unemployment_pct": pct(raw.get("unemployed"), raw.get("civilian_labor_force")),
    }


def fetch_tracts(key: str, session: requests.Session, state: str = "06", county: str = "083") -> dict:
    """Return {"year", "source_url" (no key), "tracts": {tract6: {...}}, "county": {...}}."""
    last_err = None
    for year in YEARS:
        base = f"https://api.census.gov/data/{year}/acs/acs5"
        get = "NAME," + ",".join(VARIABLES)
        try:
            resp = session.get(base, params={"get": get, "for": "tract:*", "in": f"state:{state} county:{county}", "key": key}, timeout=TIMEOUT)
            if resp.status_code == 404:
                last_err = f"{year}: not released"
                continue
            resp.raise_for_status()
            rows = resp.json()
            cty = session.get(base, params={"get": get, "for": f"county:{county}", "in": f"state:{state}", "key": key}, timeout=TIMEOUT)
            cty.raise_for_status()
            crow = cty.json()
        except (requests.RequestException, ValueError) as exc:
            last_err = f"{year}: {exc}"
            continue
        header = rows[0]
        idx = {h: i for i, h in enumerate(header)}
        tracts = {}
        for r in rows[1:]:
            raw = {name: _num(r[idx[var]]) for var, name in VARIABLES.items()}
            tracts[r[idx["tract"]]] = _derive(raw)
        ch = {h: i for i, h in enumerate(crow[0])}
        county_vals = _derive({name: _num(crow[1][ch[var]]) for var, name in VARIABLES.items()})
        public_url = f"{base}?get={get}&for=tract:*&in=state:{state}%20county:{county}"
        return {
            "year": year, "survey": f"ACS 5-year {year - 4}-{year}", "source_url": public_url,
            "variables": VARIABLES, "tracts": tracts, "county": county_vals,
            "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        }
    raise RuntimeError(f"No ACS 5-year release reachable ({last_err})")
