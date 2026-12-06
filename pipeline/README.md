# pipeline

Source adapters. Each module in `sources/` queries one primary source and returns raw values with `source_url` and `retrieved_at`.

| Module | Source | Status |
| --- | --- | --- |
| `sources/sb_county_parcels.py` | SB County assessor parcel layer | Written; checked against reference parcel 071-220-016 by `tests/test_live_verify.py` |
| `sources/fema_nfhl.py` | FEMA NFHL flood zones | Written; same check |
| Census ACS + geocoder | Demographics, tract | To do (milestone 3); uses the `CENSUS_API_KEY` secret |
| CDFI QOZ lists | Opportunity Zones | To do (milestone 3) |
| Zoning (city/county) | Zoning codes | To do; route by assessor jurisdiction |
| SEC EDGAR ABS-EE | CMBS NOI, RSF, tenants | To do (milestone 5) |

Next: a build step that runs adapters over all county parcels and writes Parquet/DuckDB files for the site.
