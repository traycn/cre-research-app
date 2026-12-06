# STATE: CRE Research App

Last updated: 2026-12-05 (after the first Verify run and the coverage fix)

## Goal
A free, GitHub-hosted CRE research app for our org that rebuilds the property data shown on Crexi property-record pages from primary public sources. It starts with Santa Barbara County, CA and puts special emphasis on comps: lot size, building SF, rentable/usable SF, base rent, NOI and cap rate.

## Current phase
Milestone 1 (skeleton) is done. Milestone 2 (parcels plus golden-parcel verification) is in progress.

## What exists in the repo
- `CLAUDE.md`, `README.md`, `LICENSE` (MIT; fill in the org name), `DATA-LICENSES.md`, `.gitignore`, `pytest.ini`
- `pipeline/sources/sb_county_parcels.py`: county GIS parcel layer (polygon SF, centroid). **South Coast only.**
- `pipeline/sources/sbc_assessor_detail.py`: assessor detail page, **countywide** (use, jurisdiction, acreage, transfer date, TRA, assessed values)
- `pipeline/sources/fema_nfhl.py`: FEMA flood zone at a point
- `tests/golden_parcels.csv`: 26 parcels with a `gis_coverage` column. Verified so far: 071-220-016 (Goleta) and 125-101-014 (Santa Maria).
- `tests/test_offline.py` (12 tests, including the detail-page parser on a saved page) and `tests/test_live_verify.py` (routed by coverage)
- Workflows `ci.yml`, `verify.yml` and `pages.yml`, on Node 24 action versions
- Comp submission issue form; placeholder `site/index.html`

## Setup status
- `CENSUS_API_KEY` secret: set
- First Verify run (47598672606): the reference parcel passed; 8 north county and Carpinteria parcels failed (outside GIS layer coverage)
- Verify run on branch `fix/countywide-parcel-coverage` (47599105832): **30/30 passed**, no Node 20 warnings. Merge to `main` pending
- GitHub Pages source = GitHub Actions: confirm in repo settings

## Data sources: status
| Source | Status |
| --- | --- |
| County GIS parcel layer | Working; South Coast only (~53.5k of ~133k parcels) |
| Assessor detail page | Working countywide; live check passing on 071-220-016 and 125-101-014 |
| FEMA NFHL | Working (reference parcel = zone X) |
| Countywide parcel polygons | **Gap:** other countywide layers found need a token |
| Census ACS + geocoder | To do (milestone 3) |
| CDFI Opportunity Zone lists (2018 + 2027-01-01) | To do (milestone 3) |
| City and county zoning | To do; route by assessor jurisdiction |
| SEC EDGAR CMBS ABS-EE | To do (milestone 5) |
| Owner names | No online county source; recorder index or bizfile only |

## Open questions
- Where to get countywide parcel polygons for free (county open data download, a request to the county GIS office, or the $300 ReportAll county file, which would conflict with free and public)
- Match-rate thresholds per field for CI
- Each county and city source's redistribution terms (`DATA-LICENSES.md`)

## Next step
1. Merge `fix/countywide-parcel-coverage` into `main`.
2. Fill in expected values for the remaining 24 golden parcels.
3. Add a per-field match-rate report to the Verify workflow.
