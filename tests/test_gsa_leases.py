"""Offline tests for the GSA IOLP leases adapter."""
import datetime as dt

import pytest

from pipeline.sources import gsa_leases as g

HDR = ["Location Code", "Real Property Asset Name", "Street Address", "City", "State", "Zip Code",
       "Building Rentable Square Feet", "Available Square Feet", "Lease Number", "Lease Effective Date", "Lease Expiration Date"]


def test_parse_rows_filters_county_and_reads_fields():
    rows = [HDR, ["CA1", "SSA OFFICE", "1 STATE ST", "SANTA MARIA", "CA", "93454", "10,500", "0", "LCA1", dt.datetime(2022, 5, 1), "05/01/2032"],
            ["CA2", "X", "2 A ST", "OXNARD", "CA", "93030", 900, 0, "LCA2", None, None],
            ["NV1", "Y", "3 B ST", "LOMPOC", "NV", "89000", 900, 0, "LNV1", None, None]]
    out, info = g.parse_rows(rows)
    assert len(out) == 1 and info["has_annual_rent"] is False
    r = out[0]
    assert (r["city"], r["rsf"], r["effective"], r["expiration"], r["rent_per_rsf"]) == ("Santa Maria", 10500.0, "2022-05-01", "2032-05-01", None)


def test_annual_rent_column_gives_rent_per_rsf():
    rows = [HDR + ["Annual Rent"], ["CA1", "OFFICE", "1 STATE ST", "GOLETA", "CA", "93117", 10000, 0, "LCA1", None, None, "$350,000"]]
    out, info = g.parse_rows(rows)
    assert info["has_annual_rent"] and out[0]["annual_rent"] == 350000.0 and out[0]["rent_per_rsf"] == 35.0


def test_missing_required_columns_raise():
    with pytest.raises(ValueError):
        g.parse_rows([["Location Code", "City"], ["CA1", "GOLETA"]])
