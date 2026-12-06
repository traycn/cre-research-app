# STATE: CRE Research App

Last updated: 2026-12-06 (visual check, golden parcels)

## Goal
A free, GitHub-hosted CRE research app for our org that rebuilds the property data shown on Crexi property-record pages from primary public sources. It starts with Santa Barbara County, CA and puts special emphasis on comps: lot size, building SF, rentable/usable SF, base rent, NOI and cap rate.

## Current phase
- Milestone 1 (skeleton): done.
- Milestone 2 (parcels + verification): 24 of 26 golden parcels hand-verified (2 left with documented reasons).
- Milestone 4 (site): first version **live** for the South Coast (PR #1 merged; deploy run 47600417571).
- Comparison grid (IREM pp. 33–34, p. 41 layout): live; reproduces the handbook sample ($17.50). Columns link to parcels by APN (sourced facts, live flood zone, distance), record rater and date, and show any county sale or CMBS loan; a column can be loaded from a submitted comp (with rent) or a sale/CMBS record (facts only, D-19). Suggest comps, auto-filled objective rows and non-binding hints (D-25).
- Milestone 3 (Census demographics, Opportunity Zones): done. Comps: submission form (empty until used), CMBS income comps (live, 22 records) and county recorded sales (apartments and land).

## What exists
- **Live site:** https://traycn.github.io/cre-research-app/. Search by APN or address. The property card shows lot size (GIS polygon and assessor acreage), county land use, FEMA flood zone (live), a parcel outline map (live) and an assessor-record link. There's also a data-quality table and deep links (`#apn=071-220-016`).
- **Nightly build:** `pipeline/build.py` runs in the `Deploy site` workflow (11:23 UTC). It writes `site/data/{parcels,meta,quality}.json`, which aren't committed. It won't publish if golden parcels go missing or stop matching.
- **Source adapters:** county GIS parcel layer (South Coast), assessor detail page (countywide), FEMA NFHL.
- **Tests:** 144 offline tests (CI, including Python/JS grid parity) and 94 live checks plus a full build check (Verify, weekly and manual).
- **Workflows:** `ci.yml`, `verify.yml` (verify + build-check), `pages.yml` (build + deploy, nightly). All on Node 24 actions.
- **Comparison grid:** `pipeline/grid.py` + `site/grid-engine.js` (parity-tested), feature catalogs for office, industrial, retail and multifamily, and `site/grid.html` (editable, CSV/JSON/print). Sample: `site/grids/irem-sample.json`.
- Comp submission issue form; `CLAUDE.md` and the docs.

## Data sources: status
| Source | Status |
| --- | --- |
| County GIS parcel layer | Working; South Coast only (53,512 parcels); allows browser requests |
| County public parcel layer (land use) | Working in the build; no browser requests |
| Assessor detail page | Working countywide (link out from the site; no browser requests) |
| FEMA NFHL | Working; allows browser requests |
| Countywide parcel polygons | **Gap:** other countywide layers need a token. North county sales and CMBS records are located by the Census Geocoder instead (D-24): tract, OZ, ACS, distance, flood |
| Opportunity Zones (CDFI lists 2018 + 2027, IRS notices) | Built; matched by 2010/2020 TIGER tracts; gated |
| Census ACS demographics (2020 tracts) | Built; newest 5-year release; not gated |
| City of Santa Barbara zoning | Built (D-22): zone, General Plan, Coastal Zone by APN (~29k City parcels); zoning fields only; gated reference |
| County / other cities' zoning | **Gap:** no public data service found |
| Rate per SF | Built (D-20): lease comps, CMBS EGI/NOI/value per SF or unit, sale $/bldg SF, $/land SF; Comps page summary |
| Commercial year built / building SF | **No free source** (D-21); CMBS and submitted comps only |
| Comp submissions (GitHub Issue form) | Built; comps.json + comps page + grid loader; empty until submitted |
| SEC EDGAR CMBS (Annex A-1) + monthly ABS-EE (D-26) | **Live**: 21 county records (after de-duplication); servicer NOI/revenue/occupancy history; `SEC_USER_AGENT` secret set; reference check gated |
| County Recent Sales search (assessor) | Built: apartment (2–4, 5+) and residential land sales, 10 years (D-23), repeat sales and CMBS links, transfer-tax price; reference check gated. Residential uses only |
| Zillow Research (ZORI, ZHVI) | Built: market context only (D-18); ZIP/city/county/metro; metro multifamily rent; attribution required; not gated |
| LoopNet / Crexi | Excluded (terms prohibit scraping) |
| GSA federal leases (IOLP, D-27) | Built: county federal leases (RSF, vacancy, term); rent only if GSA publishes it |
| Office/retail/industrial sale prices | **Gap:** not in the county search; submitted comps + CMBS only |
| Owner names | No online county source |

## Known data facts
- 071-220-016: polygon 45,207 SF vs assessor 1.14 ac (about 9% gap); land use "Nurseries, Greenhouses"; FEMA zone X; last transfer 1982.
- Many condo-unit parcels have 0 assessor acreage.

## Working rules
- PRs merge automatically when CI + Verify + build-check pass; every deploy runs `live-check`; Claude also checks the live site in a browser (D-13).

## Open questions
- Free countywide parcel polygons (county GIS office request?)
- How to show assessed values inline without a server
- Match-rate thresholds for fields not yet gated

## Next step
Owner-approved plan (2026-12-06), PRs A–F: A 10-year sales, linking, drift · B Census geocoder for north county · C grid suggestions, auto-fill, hints · D CMBS monthly (ABS-EE) · E GSA federal leases · F visual check, golden parcels. Each merges after its checks pass.

0. Owner: submit a few lease comps through the form (no free public source of rents).
1. County (unincorporated) and other cities' zoning: no public service found; consider asking County P&D GIS.
2. North county parcel polygons; office/retail/industrial sale prices.
3. Watch the first runs of the new sources (geocoder, ABS-EE, GSA, visual check) and fix anything they surface.
