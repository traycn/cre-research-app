# pipeline

Source adapters. Each module in `sources/` queries one primary source and returns raw values with `source_url` and `retrieved_at`.

| Module | Source | Status |
| --- | --- | --- |
| `sources/sb_county_parcels.py` | SB County assessor GIS parcel layer: polygon, centroid. **South Coast only** (Gaviota–Montecito, ~53.5k parcels) | Passing live check on 071-220-016 |
| `sources/sbc_assessor_detail.py` | SB County assessor detail page: **countywide**. Use, jurisdiction, acreage, transfer date, TRA, assessed values; no polygon, no owner | New; live check pending |
| `sources/fema_nfhl.py` | FEMA NFHL flood zones | Passing live check on 071-220-016 |
| Countywide parcel polygons | North county and Carpinteria geometry | To do: find a public countywide layer, or request one from the county |
| Census ACS + geocoder | Demographics, tract | To do (milestone 3); uses the `CENSUS_API_KEY` secret |
| CDFI QOZ lists | Opportunity Zones | To do (milestone 3) |
| Zoning (city/county) | Zoning codes | To do; route by assessor jurisdiction |
| SEC EDGAR ABS-EE | CMBS NOI, RSF, tenants | To do (milestone 5) |

Next: a build step that runs adapters over all county parcels and writes Parquet/DuckDB files for the site.
