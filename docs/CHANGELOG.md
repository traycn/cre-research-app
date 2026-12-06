# CHANGELOG: CRE Research App

Newest first. Each entry: date, chat topic, what changed, files and commits, follow-ups. Never delete entries; mark them superseded.

---

## 2026-12-06: Grid fixes from the live check (geocoded facts, lease ranking)

**What changed**
- PR #17 merged as 32c4a72; deploy 47695711285 passed build, deploy, live-check and visual-check. Live: both Hampton Inn records now say "servicer reported no financials" instead of $0.
- Live grid check found: (1) a loaded CMBS property with no county parcel (geocoded) showed no facts or distance, because `fillFacts` skipped every column without an APN. Geocoded facts now show. (2) Suggest comps penalized active long-term federal leases by years since the lease began, ranking a 6.6-mile loan above leases 0.3 miles away. A lease that hasn't expired now counts as current.
- Verified in headless Chrome against a local build: a geocoded CMBS column shows address, OZ and distance (6.06 mi); no page errors.

---

## 2026-12-06: Live check of plan A–F; servicer "no financials" fix

**What changed**
- PR #16 (reported vs gated) merged as 4b50add; deploy 47694280861 passed **build, deploy, live-check and visual-check**.
- Live check (browser, 2026-12-06):
  - Sales: 3,490 county sales since 2017 (1,723 arm's-length). 1,086 of 1,495 off-layer sales were geocoded. 185 sales are in a 2027 OZ. 195 repeat sales are linked; the multifamily median is +10.1%/yr (n=85).
  - CMBS: 27 records (wider discovery; was 21). 23 have servicer data from 83 ABS-EE filings, with 0 errors.
  - GSA: 15 federal leases; the current IOLP release has **no annual rent column**.
  - Drift: all 8 source counts within limits. All Comps tables aligned.
- Bug found in the live data: two Hampton Inn records showed "NOI $0, revenue $0" with no period. Servicers file zeros when they have no financials. Those are now treated as not reported (`financials_reported: false`) and shown as "servicer reported no financials". The ABS-EE cache key carries a parser version, so cached filings are re-parsed. The new reference checks also got plain-English panel labels.
- Tests: 145 offline.

---

## 2026-12-06: Plan A–F merged; first visual check caught a mislabeled panel row

**What changed**
- PR #14 (A) merged as 9eec964; deploy 47630809980 passed (10-year sales cached on main).
- PR #15 (B–F) merged as 8f9b86f. Verify passed: 0 warnings; geocode_reference 3/3, cmbs_monthly_reference 1/1, all other references matched; 94 live checks passed; land use 14/17 (reported; wording differs between the GIS layer and the assessor page). Before merging, the first real build showed **data.gov retired its CKAN API** (404), so GSA leases now find the newest file from the dataset page's links (fix in the same PR; leases_gsa.json then built).
- Deploy 47693090577: build, deploy and live-check passed; the new **visual-check failed** on one data-quality row, the reported-only land-use check (82%), drawn in the same red as a failing gated check.
- Fix (this PR): `quality.json` lists the gated checks; the panel shows reported-only rows in amber with "(reported, doesn't block publishing)"; the visual check fails only on gated rows.

---

## 2026-12-06: Visual check after deploy; 22 more hand-verified golden parcels (PR F)

**What changed**
- New `pipeline/visualcheck.py` and a `visual-check` job in `pages.yml` (D-28): headless Chromium on the live site checks the card, the data-quality panel, all Comps tables (alignment, label cells), the grid sample ($17.50), subject facts and Suggest comps, plus JS errors and script version. Run locally against a tiny fake build, it correctly flagged the expected problems (missing golden parcels, too few rows).
- `tests/golden_parcels.csv`: 24 of 26 verified (was 2), each against the assessor detail page, and South Coast ones also against the GIS layer and FEMA. 073-150-002 and 155-170-065 are left unverified with reasons. Live verification tests grow accordingly.
- Tests: 144 offline; 94 live checks collected.

---

## 2026-12-06: Federal leases from GSA IOLP (PR E)

**What changed**
- New `pipeline/sources/gsa_leases.py` (D-27): newest IOLP leases spreadsheet found from the data.gov dataset page (the old CKAN API returns 404, found in the first real build), parsed with openpyxl, filtered to county places, matched to parcels or geocoded. Writes `site/data/leases_gsa.json` and `meta.gsa_leases` (counts, columns found, whether annual rent exists). Live-check covers the file.
- Site: a "Federal leases (GSA)" table on the Comps page; GSA rent per RSF joins the office lease-rate median when published; federal leases appear in grid suggestions and can be loaded.
- Finding: IOLP's documented lease fields have no annual rent. The first real build will confirm the current release's columns.
- Tests: 144 offline (county filter, dates, rent column present or absent, header change, build integration). Headless Chrome: table, status line, suggestion and load work with no page errors.

---

## 2026-12-06: CMBS monthly servicer data from ABS-EE (PR D)

**What changed**
- New `pipeline/sources/cmbs_abs.py` (D-26): ABS-EE discovery through the SEC submissions API, yearly snapshots (latest, −12, −24, −36 months), Exhibit 102 parsing (namespace-agnostic), county filter, record matching and per-accession cache. `meta.cmbs.monthly` holds stats; `cmbs_monthly_reference` is gated.
- `cmbs.py`: 8 more FTS queries by county city; city fallback when the annex has no county column.
- Site: the CMBS table gains a "Latest servicer report" column (NOI, revenue, occupancy, period and length, loan balance and status, NOI trend by reporting period, ABS-EE link). The card and grid show the latest servicer figures.
- Finding: Courtyard Marriott Goleta's 2026-11 ABS-EE reports NOI $4,713,923 on revenue $9,899,622 for Jan–Jun 2026 (6 months), physical occupancy 86.2%, loan balance $28.0M, current.
- Tests: 140 offline (exhibit parsing against hand-read values, snapshot picking, matching, city fallback, build attach and reference gate). Headless Chrome: CMBS table aligned, servicer cell and card line render, no page errors.

---

## 2026-12-06: Suggested comps, auto-filled rows and hints in the grid (PR C)

**What changed**
- Grid: a **Suggest comps** button (ranked candidates with distance, date and figure; "Add" loads one); auto-filled retail trade area income from ACS; a "Near major transit (City)" fact row; and a hints panel (Zillow-based time adjustment for dated lease comps, county repeat-sale appreciation for sale records, and a list of auto-filled cells) that never changes the math (D-25).
- The zoning adapter also reads the City's `majorTransit` flag (non-personal; parcels gain `mt`). The column-loading code became one `applyPick` function, used by both the picker and the suggestions.
- Tests: 135 offline (transit flag through the build). Headless Chrome against a local build: suggestions rank the lease first and exclude the subject's own sale; adding it fills name and base rent; the ZORI hint computes the $ adjustment; the retail subject auto-fills trade area income; no page errors.

---

## 2026-12-06: North county facts via the Census Geocoder (PR B)

**What changed**
- New `pipeline/sources/geocode.py` (batch geocoder, cache, miss retry). The build geocodes sales and CMBS records with no South Coast parcel, then assigns 2010/2020 tracts and OZ status from the TIGER polygons (D-24). `meta.geocode` holds the counts; `geocode_reference` is gated (3 hand-checked addresses).
- Site: the sales and CMBS tables show tract and an "OZ 2027" flag for every record (marked "geocoded" when from the geocoder). The grid gives geocoded records address, tracts, OZ, ACS, distance and a live flood check instead of "not in parcel data".
- Tests: 135 offline (city-line parsing, batch CSV parsing, cache and 90-day miss retry, build geocoding with cache reuse, reference gate, outage). Headless Chrome: a geocoded record in the grid shows tract, OZ, ACS and distance, with no page errors.

---

## 2026-12-06: 10-year sales, record linking, drift checks (PR A of the owner-approved plan)

**Context.** The owner asked for everything I can do without them, done in sequence: (A) 10-year sales, record linking, drift checks; (B) north county facts via the Census geocoder; (C) suggested comps, auto-filled grid rows, adjustment hints; (D) CMBS monthly loan data; (E) government lease records; (F) a visual check after deploy and more golden parcels.

**What changed (PR A)**
- PR #13 (City zoning) merged as 976b1c0; deploy 47624311587 passed; zoning agrees with the City's AUD layer on 21,579 of 21,629 parcels (99.8%).
- Sales lookback 3 → 10 years (D-23). New `pipeline/linking.py`: repeat sales with annualized change, and sales ↔ CMBS links. New `pipeline/drift.py`: compares counts with the live build; a parcel drop over 5% blocks publishing, other drops warn.
- Site: the sales table and parcel card show prior sale and appreciation, plus CMBS links; the CMBS table shows linked sales; the data-quality panel labels all reference checks and shows the drift summary.
- Tests: 129 offline (repeat-sale CAGR and the short-gap rule, APN/address linking with a city guard, drift levels, build drift against a fake live meta, `main` refusing to publish on parcel drift).

---

## 2026-12-05: City of Santa Barbara zoning by APN

**What changed**
- PR #12 (Comps table layout fix) merged as 32492d6; deploy 47623344196 passed. Verified live: all five Comps tables lay out as tables.
- New `pipeline/sources/city_zoning.py`: City zoning, General Plan designation and Coastal Zone flag by APN from the City's parcel master, zoning fields only (D-22). It falls back to an older copy of the layer, and cross-checks against the City's AUD layer.
- Build: parcels gain `z`, `gp`, `cz`; `meta.zoning` (source, fields requested, counts, cross-check); gated `zoning_reference`.
- Site: a zoning row on the parcel card (with an "outside City zoning data" note elsewhere) and a zoning fact row in the grid; `catalogs.json` regenerated.
- Tests: 124 offline (join, fallback, outage, gate, owner-field guard; the fake server rejects any request for owner fields or `*`), plus 3 live zoning checks.

**Findings**
- The parcel master zones 29,044 City parcels (2,121 commercial or apartment); the AUD layer has 21,669; both agree on the sample checked (039-051-022 R-MH).
- Unincorporated county zoning isn't available as a public service: a county services directory that once listed "Detailed_Zoning" layers is now empty, and databasin only has overlays and old shapefiles.

**Follow-ups**
- Find county and other cities' zoning (ask County P&D GIS for a public service?).

---

## 2026-12-05: Fix Comps page table layout

**What changed**
- PR #11 (rate per SF) merged as 445795b; deploy 47620401694 passed.
- **Bug (reported by the owner with a screenshot):** on the Comps page, table cells stacked in the first columns. Cause: `site/style.css` had a page-wide `.label { display: block }` rule meant for the home-page search label. The Comps page loads `style.css` and `grid.css`, so every `<td class="label">` became a block. This had affected all Comps tables since the page was added; the live check only looked at data and status text, so it didn't catch layout.
- Fix: the rule is scoped to `label.label`. A new offline test (`tests/test_site_css.py`) fails on any unscoped `.label` rule. Date cells no longer wrap. The rate-per-SF table no longer shows "sale price per building SF" for vacant land (follow-up from PR #11).
- Verified in headless Chrome against a local build: every `td.label` in the five Comps tables computes as a table cell, every row's cells match its header, the grid page is unchanged, the search label is still a block, and there are no page errors.

**Follow-ups**
- City and county zoning by APN (next).

---

## 2026-12-05: Rate per square foot; commercial year built/SF research

**What changed**
- PR #10 (records in the grid) merged as 6eeb087; deploy 47618715043 passed.
- CMBS parser reads underwritten and most-recent **EGI** and **expenses**. It derives $/SF/yr (SF-measured properties) or $/unit (rooms, units) for revenue, NOI and value, and checks UW EGI − expenses = UW NOI. The Courtyard reference now also checks UW EGI $11,052,781, UW expenses $6,071,345 and most-recent EGI $11,052,781, read from the filing (gated as before).
- Comps page: new **Rate per square foot** table (medians by type with n and range: lease rate, CMBS revenue, NOI, value, sale $/building SF, $/land SF). The CMBS table gains revenue/NOI/value per SF (or per room/unit), EGI check warnings and "also in" deals.
- Parcel card: CMBS row shows revenue/NOI/value per SF (or per room); sale row shows $/land SF and $/building SF. Grid record text includes $/SF.
- Tests: 118 offline (EGI fields, header variants, "Second Most Recent EGI" not mis-mapped, per-SF and per-room math, EGI check). Headless Chrome run of the Comps page and card against a local fake build showed no page errors.

**Findings**
- Commercial year built and building SF aren't published free (D-21): the county parcel master is filled almost only for residential. That target is closed as "no source". The same layer has city zoning by APN, now the next target. It also holds owner names and mailing addresses, which must never be fetched.

**Follow-ups**
- City and county zoning by APN (next).

---

## 2026-12-05: Sales and CMBS records in the comparison grid; CMBS de-duplication

**What changed**
- PR #9 (Zillow market context) merged as 71d0785; deploy 47615455532 passed. Not logged earlier: PR #9 also included commit d6ffd78, which decodes Zillow's streamed CSV lines (served without a charset, so `requests` yields bytes). The first live run caught it, and an offline test now covers it. One FEMA live check failed on a connection reset during that PR and passed on rerun.
- Grid: new fact row "Recorded sale / CMBS loan" (county sales and CMBS records linked by APN, or loaded into the column). The column picker now lists submitted comps, CMBS records and arm's-length county sales of the grid's type; loading a record sets name and APN and prefills age from year built. Rent is never filled from records (D-19). The CSV export includes the records row. Long record text wraps.
- Build: CMBS rows repeating the same loan across deals are merged (`also_in`; `meta.cmbs.duplicates_merged`). Stable record IDs for CMBS and sales.
- `catalogs.json` regenerated (new fact row).
- Tests: 110 offline (dedupe, stable IDs, unique sale IDs). The grid was also run in headless Chrome against a local fake build: sale load (name, APN, fact), CMBS fact row, CMBS load with age prefill (2012 → 14), no page errors, handbook sample still $17.50.

**Follow-ups**
- Lease comps from the owner remain the missing input for market rent.
- Year built and building SF for commercial parcels; north county parcel polygons; office/retail/industrial sale prices.

---

## 2026-12-05: Zillow market context; recorded sales on the parcel card

**What changed**
- PR #8 (county recorded sales) merged; deploy 47612132448 passed build, deploy and live-check. Live: 839 sales (591 arm's-length), `sales_reference` 2/2.
- The owner declined LoopNet (terms prohibit scraping) and **approved Zillow Research as market context** (D-18; CLAUDE.md exception).
- New `pipeline/sources/zillow.py`: streams the ZORI (all homes; multifamily for the metro) and ZHVI CSVs, filters to Santa Barbara County and the "Santa Maria, CA" metro, and summarizes latest value, 1-year and 5-year change and 10-year series. It re-downloads only when Last-Modified changes and caches extracts.
- Build: `site/data/zillow.json`, `meta.zillow`, `zillow_reference` (within 2%, reported, not gated).
- Site: a "Market context (Zillow)" row on the parcel card (ZIP, then city, then county; plus metro multifamily rent), a "Recorded sale (county)" row when the parcel sold, and a Zillow regional table with rent trend lines on the Comps page. The index footer lists all sources with Zillow attribution. Live-check covers `zillow.json`.
- Tests: 108 offline; 3 new live Zillow checks.

**Findings (2026-12-05, files dated 16 Nov 2026)**
- Zillow publishes multifamily ZORI for metros only; the county's metro is "Santa Maria, CA" (RegionID 753917): $2,995/mo for Oct 2026.
- Santa Barbara County ZORI (all homes) was $3,419/mo and ZHVI $1,000,065; ZIP 93117 (Goleta) ZORI was $5,406/mo.

**Follow-ups**
- Load sales and CMBS records into the comparison grid; dedupe repeated CMBS properties.

---

## 2026-12-05: CMBS live; county recorded sales (sale comps)

**What changed**
- The owner added the `SEC_USER_AGENT` secret. Deploy run 47609851042 built with **0 warnings**; `cmbs_reference` passes 1/1, and the live Comps page shows **22 CMBS records** (5 matched to a South Coast parcel).
- New `pipeline/sources/sbc_sales.py`: reads the county Assessor's **Recent Sales** search by replaying its ASP.NET form (GET for state, POST per 6-month window, follow Next to the last page). It keeps apartment (2–4 and 5+ units) and vacant residential land sales for 3 years, with the county's transfer-tax price estimate, deed type, % reappraisable, $/land SF and arm's-length flags. Finalized windows are cached (D-17).
- Build: writes `site/data/sales.json` (joined to parcels by APN, with $/land SF on the GIS polygon); `meta.sales`; new gated `sales_reference` check.
- Site: a "Recorded sales (County Assessor)" table on the Comps page (type filter shared; "priced, full-interest grant deeds only" on by default); live-check covers `sales.json`.
- Workflows: `actions/cache` for `.cache/sales` in Deploy and Verify build-check.
- Tests: 100 offline (real captured results page, postback paging, a pager that stops advancing, column-change detection, windows, caching, build join, outage warning, gate); 4 new live tests (reference sales re-read live; assessor transfer date ≥ sale date).

**Findings (browser test, 2026-12-05)**
- The county search covers residential uses only (single family, condo, mobile home, 2–4 units, 5+ units, vacant residential land). Office, retail and industrial sales aren't published there.
- Jun–Nov 2026: 699 countywide rows, of which 476 priced; 25 were 2–4 or 5+ unit buildings. Examples: 160 Ash Ave, Carpinteria, 5+ units, $4,850,000 (6/12/2026); 406 Ellwood Beach Dr, Goleta, 5+ units, $3,235,000 (7/21/2026). History is available back to at least 2016.
- Year built and SF are filled for houses and condos but usually blank for apartment buildings.

**Follow-ups**
- Find a sale source for office, retail and industrial (none free found yet; submitted comps and CMBS cover them for now).
- Consider a parcel-card "last recorded sale" row and loading sales into the comparison grid.
- Dedupe CMBS records that repeat the same property across filings (e.g. Santa Maria - Skyway Dr).

---

## 2026-12-05: CMBS loan records from SEC EDGAR

**What changed**
- `pipeline/sources/cmbs.py`: EDGAR full-text discovery of CMBS Annex A-1 documents mentioning Santa Barbara with underwritten NOI. The parser stitches the annex's split tables by (loan id, property name) and maps columns by normalized header patterns, covering older and newer labels and footnote markers. Records are filtered to Santa Barbara County, CA, with derived UW NOI ÷ appraised value, UW NOI ÷ purchase price and value per unit, and the key fields absent from each filing listed. Filings are cached (`actions/cache`), and requests are rate-limited with a declared User-Agent.
- Build: writes `site/data/cmbs.json` (records matched to parcels by normalized address when unique); `meta.cmbs` summary; a gated `cmbs_reference` check whenever records are collected (D-16).
- Site: CMBS table on the Comps page (type filter shared); a CMBS row on the parcel card when a filing matches the parcel; live-check covers `cmbs.json`.
- Tests: 88 offline (fixture shaped like a real annex, both header styles, header mapping, address keys, build integration, gate).

**Findings (browser test against EDGAR, 2026-12-05)**
- 22 Annex A-1 filings (2015–2025) contain 22 Santa Barbara County property records: office (Santa Barbara Tech Center, DaVita Santa Maria, Airpark Drive, Santa Barbara Corporate Center, 201 Mentor Drive), retail (Santa Maria Commerce, Carrillo Plaza, Santa Maria Broadway Plaza, Enos Ranch, Dollar General Lompoc), multifamily (Verano Courtyard), hospitality (Courtyard Marriott Goleta, Hampton Inn Goleta, Hilton Garden Inn Lompoc, Hampton Inn Buellton), self storage (5) and mixed use (El Paseo).
- Example: Courtyard Marriott Goleta, UW NOI $4,981,435, appraised $52,500,000 (3/29/2023), so UW NOI ÷ value is 9.49%.

**Blocked**
- The first real build got **403 from SEC**: EDGAR requires a User-Agent with a contact email. The owner needs to add an Actions secret `SEC_USER_AGENT` (e.g. "Org Name name@example.com"). Until then, CMBS is skipped with a warning and the rest of the site builds normally.

---

## 2026-12-05: Comp intake (issue form → comp database → grid)

**What changed**
- PR #4 (demographics, live check, auto-merge rule) and PR #5 (asset versioning) merged. Each passed CI, Verify, build-check, deploy and live-check, plus a browser check.
- The comp issue form now has structured fields: comp and property type, status, date, building SF, RSF, USF, year built, sale price, NOI and basis, cap rate and basis, base rent, rent period, lease type, concessions, pass-throughs, tenant improvements, term, days on market, features, source, permission.
- `pipeline/sources/comps.py`: fetches `comp` issues (GitHub API, Actions token), parses bodies by the form's own labels, normalizes to IREM effective rent, derives $/SF, load factor and cap rate from NOI ÷ price, applies inclusion rules and per-comp checks (D-15).
- Build: writes `site/data/comps.json` (with parcel facts joined by APN); `meta.comps` holds count, verified, exclusions with reasons, and form link. Deploy runs on issue events; the workflows get `issues: read`.
- Site: `comps.html` (filter by type, sale/lease, verified; every row links to its submission; checks shown). The grid gets a "Load from comp database" picker per column (name, rent block, APN facts, a source link with status and verified mark). Nav links added; live-check covers the comps page and data.
- `pyyaml` added. Tests: 66 offline.

**Verified locally**
- Sample lease comp: $1.65/SF/mo NNN, $0.10 concessions, $0.35 pass-throughs → $19.80/yr base, $22.80/yr effective. Loaded into a grid with a second comp → market rent $21.60.

**Follow-ups**
- The database is empty until comps are submitted.
- Next: SEC EDGAR CMBS income data; a source for year built and building SF; north county parcel polygons.

---

## 2026-12-05: Fix stale browser code after deploys (asset versioning)

**What happened**
- After PR #4 deployed, the live check in the browser showed the card without the new demographics row: the browser ran a cached `app.js` from before the deploy, though the server had the new file. Returning users would see stale pages until their cache expired.

**What changed**
- `pipeline/stamp.py`: the deploy stamps local `.js`/`.css` URLs in `site/*.html` with `?v=<commit>`. External CDN URLs are untouched.
- `live-check` now also confirms the home page loads `app.js?v=<this commit>`.
- Tests: 53 offline.

**Verified**
- With fresh code the 411 State St card shows tract demographics: population 3,533; median household income $55,532 (county $98,161); renters 87.4%.

---

## 2026-12-05: Census demographics, automatic live-site check, auto-merge policy

**What changed**
- PR #3 merged. Live check: 411 State St shows OZ 2027 Yes / 2018 No with the change flag; quality 100% (tract_2010 18/18, tract_2020 18/18, oz_lists 2/2). **1,452 South Coast parcels become Opportunity Zones on 2027-01-01**, all in tract 06083000900; no South Coast parcel was in a 2018 zone (those tracts are in north county, not yet in the parcel data).
- `pipeline/sources/acs.py`: Census ACS 5-year by 2020 tract plus the county total (newest release; 2020–2024 at present). The build adds `meta.acs` and an `acs` consistency block to quality.json. `CENSUS_API_KEY` is passed to the deploy and build-check jobs.
- Card: a "Tract demographics" row with county comparison and source. Grid facts: tract population, median household income, renter %.
- `pipeline/livecheck.py` plus a `live-check` job in `Deploy site`, run after every deploy.
- CLAUDE.md: the owner's auto-merge + live-check rule. Decisions D-13 and D-14.
- Tests: 51 offline (ACS parsing, sentinels, key never in outputs, missing-key warning, live-check pass and fail cases).

**Follow-ups**
- Comp intake (next).

---

## 2026-12-05: Opportunity Zones (2018 and 2027 designations)

**What changed**
- `pipeline/sources/census_tracts.py`: 2010 and 2020 tract boundaries for the county from Census TIGERweb (90 and 109 tracts), with point-in-tract matching (handles holes).
- `pipeline/sources/qoz.py`: downloads the official CDFI Fund lists (2018 and 2027) and extracts county tracts (text or numeric cells). `openpyxl` added.
- `tests/reference/qoz_06083.json`: county tracts as printed in IRS Notice 2018-48 (7 tracts) and IRS Notice 2026-67 (7 tracts, 2 rural).
- Build: each parcel gets `t10`/`t20`; `meta.json` gets OZ lists, sources, labels and periods; quality checks `tract_2010`, `tract_2020` and `oz_lists`, all gated (D-12).
- Golden parcels: 2010 and 2020 tracts for the 18 South Coast parcels, verified with the Census geocoder on 2026-12-05.
- Site: the card shows OZ status for both designations with tract, notice and list links, plus a flag when status changes on 2027-01-01. Grid facts gain two OZ rows. The data-quality table shows the new checks.
- Tests: 48 offline (workbook parsing, hole-aware point-in-tract, OZ and tract gate failures, build integration).

**Findings**
- Six downtown Santa Barbara test parcels (411 and 418 State St, 21 E Anapamu, 10 E Figueroa, 630 Chapala, 30 E Canon Perdido) are in 2020 tract 06083000900, which is on the 2027–2036 list but not the 2018 list. Crexi's logged-out "Opportunity Zone: No" for these reflects only the 2018 list.
- Sources disagree on when the 2018 zones end (2026 vs 2028); none is asserted.

**Follow-ups**
- Confirm the live build parses both CDFI spreadsheets and passes the gate.

---

## 2026-12-05: Grids linked to parcels; rater and date per column

**What changed**
- Grid columns (subject and comps) take an **APN**. For South Coast parcels the grid fills in public-record facts from the nightly build, each with a source link: address, GIS lot SF, assessor acreage, county land use, FEMA flood zone (looked up live) and distance to the subject. Facts and source URLs are saved into the grid JSON and the CSV export (a "Public record facts" block). Parcels outside the build show "Not in South Coast parcel data" with an assessor-record link.
- **Rated by / Rated on** per column. Both engines warn when a column has ratings but no rater or date, and when ratings are over 12 months old (`RATING_MAX_AGE_DAYS = 365`). The IREM sample now records its rater as the handbook and warns that its ratings are undated.
- Parcel card → "Open as subject in comparison grid" (`grid.html?subject=APN&type=…`, type guessed from county land use).
- `pipeline/grid_features.py`: `FACT_ROWS`, `RATING_MAX_AGE_DAYS`; `site/grids/catalogs.json` regenerated.
- Tests: 43 offline (staleness at 399 days, no warning without ratings, CSV facts block, a parity variant with mixed rater states).

**Follow-ups**
- Opportunity Zone flags in facts (next).
- Year built and building SF need a source (county roll or permits) before Age can be pre-filled.

---

## 2026-12-05: Comparison grid engine (IREM p. 33 method, p. 41 layout)

**What changed**
- `pipeline/grid_features.py`: feature catalogs for office (the IREM p. 41 rows), industrial, retail and multifamily, with a comparison kind and likely source per feature. Rating scale per the handbook. Exported to `site/grids/catalogs.json`, with a test that keeps the two identical.
- `pipeline/grid.py`: the grid engine. Effective rent from parts, reconciliation errors, sign-rule checks, at least 3 comps, market rent (average, median, range), gross potential income, CSV export in the p. 41 layout, strict save validation, CLI.
- `site/grid-engine.js`: the browser twin of the engine. `tests/grid_parity.js` and a pytest parity test check that both give identical results on 4 grid variants. Found and fixed a 1-cent rounding difference (19.125); both now round half up.
- `site/grid.html`, `grid.js`, `grid.css`: an editable grid in the p. 41 layout. Start from the IREM sample or a new office, industrial, retail or multifamily grid; add or remove comps; live totals and issue highlighting; market rent and gross potential income; CSV and JSON download, open JSON, print. Drafts are kept in the browser only. Linked from the home page.
- `site/grids/irem-sample.json`: the handbook's p. 41 sample, transcribed as printed, with provenance notes.
- CI checks all site JavaScript files. Decision D-11.

**Results**
- The engine reproduces the handbook: totals −$2.25 / −$1.75 / +$3.50, adjusted $15.75 / $17.25 / $19.50, market rent **$17.50**. It flags the sample's 3 effective-rent mismatches ($12/$13/$13 base vs $18/$19/$16 effective with blank parts). All of the sample's adjustments agree with its ratings. With pass-throughs of $6/$6/$3 the grid reconciles and saves.
- Offline tests: 39 passed. Headless render: totals, reconciliation, a wrong-direction flag and a new industrial grid all work, with no script errors.

**Follow-ups**
- Link grids to parcels (pre-fill objective features such as age, lot SF, zoning, flood and OZ from the search data, with sources).
- Record rater and date per rating; photos per comp.
- Shared grid storage, and comp intake from the issue form into grids.
- Opportunity Zones (milestone 3).

---

## 2026-12-05: Search MVP merged and live

**What changed**
- Merged PR #1 (`feat/search-mvp`) into `main` after CI (20/20), Verify (30/30) and the full build check all passed.
- Deploy site run 47600417571: build and deploy succeeded.
- Live check at https://traycn.github.io/cre-research-app/: 53,512 parcels load. 071-220-016 shows its outline on the map and FEMA Zone X, and the data-quality table is 100% (golden present 18/18). Address search ("411 state") and APN-prefix search ("039-23") work.

**Follow-ups**
- Hand-verify more golden parcels; milestone 3 (Census, Opportunity Zones).

---

## 2026-12-05: Parcel search MVP (milestone 4, South Coast)

**What changed**
- `pipeline/build.py`: a nightly build pages through the county GIS parcel layer (53,512 South Coast parcels: APN, situs, assessor acreage, polygon SF, centroid), joins county land use, and writes `parcels.json`, `meta.json` and `quality.json` into `site/data` at deploy time (not committed). Quality gate added (D-10).
- `site/`: a search page by APN or address. The property card shows lot size (GIS and assessor), land use, flood zone (live from FEMA) and a parcel outline map (live from the county GIS, OpenStreetMap tiles), with a source link on every value. It also has an assessor-record link, a flag when acreage and polygon differ by more than 10%, a data-quality table and deep links (`#apn=`).
- `pages.yml`: builds data, then deploys; runs nightly at 11:23 UTC plus on push. `verify.yml`: added a full `build-check` job. `ci.yml`: added a JavaScript syntax check.
- Tests: 8 new offline tests for the build (pagination, land-use join and fallback, empty-layer refusal, quality scoring, gate).
- Decisions D-09 and D-10.

**Results**
- Verify run 47600123633 on `feat/search-mvp`: live checks 30/30. Full build: 53,512 parcels, gate passed (golden present 18/18; address, lot SF and land use 1/1 each), 0 warnings. parcels.json is 8.0 MB raw / 1.0 MB gzipped.
- Local headless render with sample data: search, card, flags, deep link and quality table work, with no script errors. The map and FEMA lookups can only be checked on the live site.

**Follow-ups**
- ~~After deploy, check the live map and flood lookups.~~ Done; see the entry above.
- Fill in expected values for the remaining golden parcels (the gate grows with them).
- North county parcel polygons; inline assessor values (needs a source that allows browser requests, or a nightly fetch for selected parcels).

---

## 2026-12-05: Merge coverage fix to main

**What changed**
- Fast-forward merged `fix/countywide-parcel-coverage` (c272f98, 4a69999) into `main` at the user's request.

**Follow-ups**
- Confirm that CI on `main` is green.
- Fill in expected values for the remaining 24 golden parcels; add a per-field match-rate report.

---

## 2026-12-05: Fix first Verify run (county layer coverage)

**What happened**
- First Verify run (Actions run 47598672606): the reference parcel 071-220-016 **passed** all live checks (situs, polygon SF within 2%, FEMA zone X). 18 of 25 other parcels were found. The 8 Carpinteria, Santa Maria and Lompoc parcels failed with "not found in county parcel layer".
- Cause: the county GIS parcel layer covers only the South Coast (extent about -120.19 to -119.59 longitude, 53,512 parcels). This is a coverage gap, not bad data.

**What changed**
- Added `pipeline/sources/sbc_assessor_detail.py`, a countywide parser for the assessor detail page (use, jurisdiction, acreage, transfer date, TRA, assessed values), with an offline fixture test.
- `tests/golden_parcels.csv`: added `gis_coverage`, `expected_use_description`, `expected_jurisdiction` and `expected_acreage`. Verified 125-101-014 (Santa Maria) from the assessor page. Added county use and jurisdiction for 071-220-016.
- Live tests now route by coverage: polygon and flood checks on South Coast parcels, detail-page checks countywide. There's a 0.5 s pause between requests.
- Workflows: bumped actions to Node 24 versions (checkout v7, setup-python v7, upload-artifact v7, configure-pages v6, upload-pages-artifact v5, deploy-pages v5) to clear the Node 20 deprecation warning.
- Added decision D-08.

**Findings**
- The county use for 071-220-016 is "Nurseries, Greenhouses", which explains Crexi's "Agricultural" sub type despite IG zoning.
- 071-220-016's last transfer was 1982 (Prop 13 base). Net assessed value is $677,071, far below market.

**Result**
- Verify run 47599105832 on the fix branch: 30/30 live tests passed (all 26 parcels found; both verified parcels match), with no Node 20 deprecation warning.

**Follow-ups**
- ~~Merge the fix branch into `main`.~~ Done (see the merge entry above).
- Find a countywide public parcel-polygon source, or request one from the county.
- Fill in expected values for the remaining 24 golden parcels.

---

## 2026-12-05: Initial repo scaffold

**What changed**
- Created the repo layout: `pipeline/`, `site/`, `tests/`, `docs/`, `.github/`.
- Added `CLAUDE.md` with the ground rules and the change-tracking routine, plus README, MIT LICENSE (org name placeholder), DATA-LICENSES.md and .gitignore.
- Wrote source adapters for the SB County assessor parcel layer and FEMA NFHL.
- Added the golden parcels (26 APNs; 1 hand-verified), offline tests and live verification tests.
- Added workflows: CI (offline tests), Verify (live, weekly and manual, reads `CENSUS_API_KEY`) and Deploy site (GitHub Pages).
- Added a comp submission issue form.
- The user obtained a Census API key and saved it as a repo secret.

**Files**
- All files in the initial commit.

**Follow-ups**
- Run the Verify workflow and confirm the reference parcel passes.
- Fill in expected values for the remaining golden parcels.
- Replace `<YOUR ORGANIZATION>` in LICENSE.

---

## 2026-12-04: Research and planning (pre-project chat)

**What changed**
- Reviewed the Crexi property record for APN 071-220-016 (5320 Overpass Rd, Goleta) and listed every field on both its tabs.
- Traced each field to a likely upstream source: Regrid parcel schema, a national deed/assessor vendor, First Street, Zoneomics, a skip-trace vendor, Crexi's own comps and CMBS data.
- Comps deep dive: public records give lot SF, gross building SF, sale date, parties and loans. Price must be backed out of the documentary transfer tax ($0.55 per $500 in SB County). NOI, cap rate, rent and rentable/usable SF come only from listings and offering memorandums, CMBS ABS-EE filings, broker comps or user submissions.
- Verified the reference parcel against the county parcel layer and FEMA NFHL; APN, address, lot size and flood matched.
- Ran a 25-parcel research sample. Primary-source scoring was blocked by tool access, but it found 10 kinds of data problems on Crexi (stale zoning codes, acreage vs. polygon gaps, malformed APNs, placeholder values and more).
- Confirmed that Crexi's Terms of Service prohibit scraping.
- Chose the direction: a free, static-first GitHub build with verification in CI.

**Files**
- Teardown doc: https://claude.ai/artifact/C6ta9qXnoaHphTB1NgvbJJ
- `06-RESEARCH-REPORT-25-parcels.md`, `CRE-research-key-facts.md`, `05-KICKOFF-PROMPT.md`, `02-STATE.md`, `04-DECISIONS.md`

**Follow-ups**
- Create the GitHub repo; get a free Census API key.
- Re-run the 25-parcel scoring from a script (GitHub Actions) instead of an AI fetch tool.
