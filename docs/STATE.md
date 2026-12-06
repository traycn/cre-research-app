# STATE: CRE Research App

Last updated: 2026-12-05 (initial repo scaffold)

## Goal
A free, GitHub-hosted CRE research app for our org that rebuilds the property data shown on Crexi property-record pages from primary public sources. It starts with Santa Barbara County, CA and puts special emphasis on comps: lot size, building SF, rentable/usable SF, base rent, NOI and cap rate.

## Current phase
Milestone 1 (skeleton) is in place in the initial push. Milestone 2 (parcels plus golden-parcel verification) has started: the adapters and the reference-parcel test are written.

## What exists in the repo
- `CLAUDE.md` (rules and the change-tracking routine), `README.md`, `LICENSE` (MIT; fill in the org name), `DATA-LICENSES.md`, `.gitignore`, `pytest.ini`
- `pipeline/sources/sb_county_parcels.py`: SB County assessor parcel layer adapter (APN, situs, acreage, polygon SF, centroid, source URL, retrieval time)
- `pipeline/sources/fema_nfhl.py`: FEMA flood zone lookup at a point
- `tests/golden_parcels.csv`: 26 parcels from the research sample. Only 071-220-016 has hand-verified expected values.
- `tests/test_offline.py`: golden-file and APN checks (run in CI on every push)
- `tests/test_live_verify.py`: live checks against the county layer and FEMA (`pytest -m live`)
- `.github/workflows/`: `ci.yml` (offline tests), `verify.yml` (live checks, weekly and manual; reads `CENSUS_API_KEY`), `pages.yml` (deploys `site/`)
- `.github/ISSUE_TEMPLATE/comp-submission.yml`: comp submission form with a license checkbox
- `site/index.html`: placeholder page
- `docs/`: STATE, CHANGELOG, DECISIONS, KICKOFF-PROMPT, RESEARCH-REPORT, KEY-FACTS

## Setup status
- Census API key: obtained and saved as the `CENSUS_API_KEY` secret (per the user)
- GitHub Pages source set to GitHub Actions: confirm in repo settings
- The live tests have **not yet been run** from GitHub Actions; the authoring environment couldn't reach the endpoints

## Data sources: status
| Source | Status |
| --- | --- |
| SB County assessor parcel layer | Adapter written; awaiting the first Actions run |
| FEMA NFHL | Adapter written; awaiting the first Actions run |
| Census ACS + geocoder | To do (milestone 3) |
| CDFI Opportunity Zone lists (2018 + 2027-01-01) | To do (milestone 3) |
| City and county zoning | To do; route by assessor jurisdiction |
| SEC EDGAR CMBS ABS-EE | To do (milestone 5) |
| Owner names | No online county source; recorder index or bizfile only |

## Open questions
- Match-rate thresholds per field for CI
- Each county and city source's redistribution terms (`DATA-LICENSES.md`)
- Whether any licensed data is ever in scope (it can't go in this public repo)

## Next step
1. Push, then run **Actions → Verify against primary sources** and confirm the reference parcel passes.
2. Fill in expected values for the other 25 golden parcels from primary sources (milestone 2).
3. Add a match-rate report per field to the verify workflow.
