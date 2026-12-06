"""Qualified Opportunity Zone tract lists, from the official CDFI Fund spreadsheets.

Two designations:
  2018  designated 2018 on 2010 census tracts (IRS Notice 2018-48)
  2027  designated 2026-11-05, effective 2027-01-01 through 2036-12-31, on 2020
        census tracts (IRS Notice 2026-67)

The end date of the 2018 designations is not stated here: sources disagree
(2026 vs 2028) and IRS Notice 2026-40 sets transition rules. The site links
the notices instead of asserting a date.
"""
from __future__ import annotations

import datetime as dt
import io
import re

import requests

LISTS = {
    "2018": {
        "url": "https://www.cdfifund.gov/system/files/documents/designated-qozs.12.14.18.xlsx",
        "notice": "https://www.irs.gov/pub/irs-drop/n-18-48.pdf",
        "notice_name": "IRS Notice 2018-48",
        "tract_vintage": "2010",
        "label": "2018 designation (OZ 1.0)",
        "period": "Designated 2018; see IRS Notice 2026-40 for transition rules after 2026",
    },
    "2027": {
        "url": "https://www.cdfifund.gov/system/files/2026-11/final_oz2_designations.xlsx",
        "notice": "https://www.irs.gov/pub/irs-drop/n-26-67.pdf",
        "notice_name": "IRS Notice 2026-67",
        "tract_vintage": "2020",
        "label": "2027 designation (OZ 2.0)",
        "period": "2027-01-01 through 2036-12-31",
    },
}
TRANSITION_NOTICE = "https://www.irs.gov/pub/irs-drop/n-26-40.pdf"
TIMEOUT = 120
_TRACT = re.compile(r"^\d{10,11}$")


def tracts_in_workbook(content: bytes, county_prefix: str) -> set[str]:
    """Every 11-digit census tract ID in the workbook that starts with county_prefix (e.g. 06083)."""
    from openpyxl import load_workbook  # imported here so offline tests don't need it unless used

    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    found = set()
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            for v in row:
                if v is None:
                    continue
                s = str(int(v)) if isinstance(v, (int, float)) and float(v).is_integer() else str(v).strip()
                if _TRACT.match(s):
                    s = s.zfill(11)
                    if s.startswith(county_prefix):
                        found.add(s)
    return found


def fetch_list(key: str, session: requests.Session, county_prefix: str = "06083") -> dict:
    spec = LISTS[key]
    resp = session.get(spec["url"], timeout=TIMEOUT)
    resp.raise_for_status()
    tracts = tracts_in_workbook(resp.content, county_prefix)
    if not tracts:
        raise RuntimeError(f"No {county_prefix} tracts found in {spec['url']}")
    return {**spec, "key": key, "tracts": sorted(tracts),
            "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
