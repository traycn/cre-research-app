"""Santa Barbara County Assessor parcel detail page (countywide, HTML).

Source: https://sbcassessor.com/Assessor/details.aspx?apn=<9 digits>
Covers the whole county, including Santa Maria, Lompoc and Carpinteria,
which the county GIS parcel layer does not. Gives situs, last transfer
date, TRA, use description, jurisdiction, acreage and assessed values.
No owner name and no parcel polygon.

Values are read from the page's stable <span id="Lbl..."> elements.
Keep request volume low (verification and backfill only) and identify
the client with a User-Agent.
"""
from __future__ import annotations

import datetime as dt
from html.parser import HTMLParser

import requests

from .sb_county_parcels import normalize_apn

DETAIL_URL = "https://sbcassessor.com/Assessor/details.aspx"
TIMEOUT = 30

FIELD_IDS = {
    "LblAPN": "apn",
    "LblAddress": "situs1",
    "LblCity": "situs2",
    "LblTransferDate": "transfer_date",
    "LblTRA": "tra",
    "LblDocNum": "document_number",
    "LblUseCode": "use_description",
    "LblJurisdiction": "jurisdiction",
    "LblAcreage": "assessor_acreage",
    "LblLand": "land_value",
    "LblImprove": "improvement_value",
    "LblPersonal": "personal_property_value",
    "LblHomeOwnerExem": "homeowner_exemption",
    "LblOtherExem": "other_exemption",
    "LblNetVal": "net_assessed_value",
}
MONEY_FIELDS = {
    "land_value", "improvement_value", "personal_property_value",
    "homeowner_exemption", "other_exemption", "net_assessed_value",
}


class _LabelParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.values: dict[str, str] = {}
        self._current: str | None = None
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "span":
            span_id = dict(attrs).get("id")
            if span_id in FIELD_IDS:
                self._current, self._buf = span_id, []

    def handle_data(self, data):
        if self._current:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "span" and self._current:
            self.values[FIELD_IDS[self._current]] = " ".join("".join(self._buf).split())
            self._current = None


def _money(text: str) -> int | None:
    if not text:
        return None
    neg = text.startswith("(") and text.endswith(")")
    digits = "".join(ch for ch in text if ch.isdigit())
    if not digits:
        return None
    return -int(digits) if neg else int(digits)


def parse_detail_html(html: str) -> dict:
    """Parse a detail page into raw values (no network). Used by tests."""
    parser = _LabelParser()
    parser.feed(html)
    raw = parser.values
    out: dict = {k: raw.get(k) for k in FIELD_IDS.values()}
    for k in MONEY_FIELDS:
        out[k] = _money(raw.get(k, ""))
    acreage = raw.get("assessor_acreage")
    out["assessor_acreage"] = float(acreage) if acreage else None
    return out


def fetch_detail(apn: str, session: requests.Session | None = None) -> dict:
    apn_n = normalize_apn(apn)
    http = session or requests
    resp = http.get(DETAIL_URL, params={"apn": apn_n.replace("-", "")}, timeout=TIMEOUT)
    resp.raise_for_status()
    data = parse_detail_html(resp.text)
    if not data.get("apn"):
        raise LookupError(f"APN {apn_n} not found on assessor detail page")
    if data["apn"] != apn_n:  # the research run once saw the wrong parcel returned
        raise RuntimeError(f"Asked for {apn_n}, got {data['apn']}")
    data.update({
        "fips": "06083",
        "source_url": resp.url,
        "retrieved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    })
    return data
