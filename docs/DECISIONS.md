# DECISIONS: CRE Research App

A record of decisions and why they were made. Format per entry: ID, date, status (Accepted / Superseded by D-xx / Proposed), decision, why, consequences.

---

**D-01 (2026-12-04), Accepted.** Rebuild the data from primary public sources; use Crexi only as a guide to which fields to build.
- *Why:* Crexi's Terms of Service prohibit scraping, and its paid values are masked anyway.
- *Consequences:* We need one adapter per source, and some fields (owner contacts, Crexi comps) are out of reach without licensing.

**D-02 (2026-12-04), Accepted.** Start with Santa Barbara County, CA, end to end, before adding other counties.
- *Why:* One county proves the pipeline and the verification; others become new adapters.

**D-03 (2026-12-04), Proposed.** Host for free: static-first on GitHub Pages, with data pulled and built on a schedule by GitHub Actions and queried in the browser.
- *Why:* Zero cost and nothing to keep running.
- *Consequences:* No server-side database; data must fit GitHub's file and site limits. On the free plan, Pages likely requires a public repo, so all published data must be redistributable. Confirm against GitHub docs before accepting.

**D-04 (2026-12-04), Accepted.** For lot size, use the county parcel polygon area as the reference; store the assessor's acreage as a separate field.
- *Why:* On the reference parcel, the county's acreage is about 10% larger than its own polygon, while Crexi matches the polygon to within 0.1%.

**D-05 (2026-12-04), Accepted.** Route zoning lookups by the assessor's jurisdiction field, not the mailing city.
- *Why:* Some parcels with a Goleta address are in the City of Santa Barbara's jurisdiction.

**D-06 (2026-12-04), Accepted.** Treat comps (NOI, cap rate, rents, RSF/USF) as data we collect: SEC EDGAR CMBS filings plus user submissions. Record the source and status (asking, closed, pro forma, verified) on every comp field.
- *Why:* None of these fields exist in free public records.

**D-07 (2026-12-04), Accepted.** Verification runs in CI against golden parcels and reports a match rate per field.
- *Why:* The research run showed that unverified data has systematic problems.

**D-08 (2026-12-05), Accepted.** Parcel data comes from two county sources. The GIS parcel layer supplies polygons on the South Coast; the assessor detail page supplies use, jurisdiction, acreage, transfer date and values countywide.
- *Why:* The first Verify run showed the GIS layer (`ParcelBaseMap`, and `Assessors_Parcels_County_Public`) covers only about 53.5k South Coast parcels, out of about 133k countywide. Carpinteria, Santa Maria and Lompoc parcels were "not found". The detail page covers them. Other countywide layers found need a login token.
- *Consequences:* North county parcels have no polygon yet, so lot SF there comes only from assessor acreage. Each golden parcel records its `gis_coverage`. Requests to the detail page are kept low-volume with a declared User-Agent.

**D-09 (2026-12-05), Accepted.** The first search site uses a plain JSON parcel file (built nightly) searched in the browser, plus live browser calls for parcel outline (county GIS) and flood zone (FEMA). The assessor record is a link out. This supersedes the DuckDB-WASM/Parquet plan in D-03 for now.
- *Why:* 53.5k parcels is 8 MB raw / ~1 MB gzipped, small enough for plain JavaScript search with no extra libraries. The county GIS and FEMA allow browser (cross-origin) requests; sbcassessor.com and the county public land-use layer do not.
- *Consequences:* Assessed values, last transfer and jurisdiction aren't shown inline yet. Revisit DuckDB-WASM/Parquet when north county or more fields push the file size up.

**D-10 (2026-12-05), Accepted.** The nightly build refuses to publish (and the previous site stays live) if any South Coast golden parcel is missing from the build, or any hand-verified address or lot SF stops matching. Land use is reported but not gated, because its layer is optional.
- *Why:* A bad pull from a county server should never replace a good site.

**D-11 (2026-12-05), Accepted.** Market rent comes from an IREM comparison grid (Management Plan Handbook pp. 33–34, layout p. 41): effective rent = base − concessions + pass-throughs + tenant-paid improvements; per-feature dollar adjustments (inferior comp → positive, superior → negative); market rent = average adjusted effective rent; × rentable SF or units = gross potential income.
- *Ratings:* the handbook's 5-point scale (poor, fair, good, very good, excellent), with "great" treated as "very good".
- *Integrity:* every total is recomputed from its parts. A reported effective rent that doesn't equal its parts is an error, wrong-direction adjustments are errors, and equal-rated adjustments are warnings.
- *One engine, two runtimes:* `pipeline/grid.py` and `site/grid-engine.js`, kept identical by a parity test. Money rounds half away from zero.
- *Why:* this is the method the user specified and the format brokers expect. The handbook's own sample is the reference test, and the grid catches the sample's base-vs-effective rent inconsistency.
- *Consequences:* ratings and dollar adjustments are analyst judgment until enough verified lease comps exist for a model to suggest them. Grids are saved as JSON files the user downloads; there's no shared storage yet.

**D-12 (2026-12-05), Accepted.** Opportunity Zone status is computed for both designations from official sources: the CDFI Fund spreadsheets (2018: `designated-qozs.12.14.18.xlsx`; 2027: `final_oz2_designations.xlsx`), checked against the county tracts printed in IRS Notices 2018-48 and 2026-67. Parcels are matched to **2010** tracts for the 2018 list and **2020** tracts for the 2027 list, using Census TIGERweb boundaries.
- *2018 end date:* no end date is shown for the 2018 designations. Sources disagree (2026 vs 2028), and IRS Notice 2026-40 sets transition rules; the site links the notices. The 2027 designation is stated as 2027-01-01 through 2036-12-31 (IRS Notice 2026-67).
- *Gate:* the build won't publish if either spreadsheet's county tracts differ from the IRS notice, or if a golden parcel's tract differs from the Census geocoder value.
- *Why:* OZ status is a tax fact investors rely on, it changes on 2027-01-01, and Crexi's logged-out flags reflect only the 2018 list (e.g. 411 State St).

**D-13 (2026-12-05), Accepted.** Pull requests are merged automatically once CI, Verify and the full build-check pass. After each deploy, an automated `live-check` job confirms the live site serves the new build (matching build time, pages load, parcel count, the reference parcel's facts, quality gate at 100%, the 2027 OZ list), and Claude also checks the live site in a browser.
- *Why:* the owner's standing instruction (2026-12-05), recorded in CLAUDE.md.

**D-14 (2026-12-05), Accepted.** Location demographics come from the Census ACS 5-year estimates by 2020 tract, taking the newest release available (2025, then 2024, then 2023): population, median household income, median age, housing units, vacancy %, renter %, unemployment %. County values are shown for comparison.
- *Not gated:* if the key or API is unavailable, the build publishes with a warning.
- *Consistency:* the sum of tract populations vs the county estimate is reported. ACS "not available" sentinels become null. The key never appears in outputs.

**D-15 (2026-12-05), Accepted.** The comp database is built from GitHub Issue form submissions labeled `comp`. A comp is included only if the permission checkbox is ticked and it isn't labeled `rejected`; the `verified` label marks maintainer-checked comps. The parser reads labels from the form file itself, so form and parser can't drift. Rents are normalized to the IREM basis (annual $/RSF; multifamily $/unit/month): effective = base − concessions + pass-throughs + tenant-paid improvements.
- *Checks per comp (shown, not exclusions):* missing APN or date; sale without price; lease without base rent; rent without a period; stated cap rate vs NOI ÷ price differing by more than 0.25 points.
- *Refresh:* the site rebuilds on issue events (opened, edited, labeled, closed).
- *Why:* there's no free public source of rents, NOI or cap rates (D-06), so comps must be contributed with provenance and permission.
- *Consequences:* submissions are public. The database starts empty; quality depends on contributors and on maintainer review labels.

**D-16 (2026-12-05), Accepted.** Income and valuation comps come from CMBS Annex A-1 loan tables on SEC EDGAR, found by full-text search for the county together with underwritten NOI. Each record keeps address, type, year built and renovated, size, occupancy, most recent and underwritten NOI and NCF, appraised value and date, largest tenant, QOZ flag and purchase price (acquisitions), plus deal, form, filing date and URL.
- *Derived:* UW NOI ÷ appraised value is labeled lender underwriting at securitization, not a sale cap rate. UW NOI ÷ purchase price appears only when a purchase price exists.
- *Parcel match:* by normalized street address against county situs; a match is kept only when it's unique.
- *Not gated:* SEC access requires a `SEC_USER_AGENT` secret with a contact email, and a missing secret or 403 is a warning. When records are collected, the parser must reproduce hand-read values from a known filing (`tests/reference/cmbs_reference.json`), and that check is gated.
- *Why:* the only free raw source of property NOI and appraised value (D-06). Coverage is limited to properties with CMBS loans (22 county records found in a browser test, 2016–2025).

**D-17 (2026-12-05), Accepted.** Sale comps come from the county Assessor's Recent Sales search (sbcassessor.com, `SearchPropertySales.aspx`), read by replaying its ASP.NET form (one 6-month window per search, trustee's deeds excluded, every page followed). Kept: "Residential 2-4 Units", "Residential 5 or More Units" (multifamily) and "Vacant Residential Land" (land) for the last 3 years (`SALES_YEARS`).
- *Price:* the county's "Estimated Sale Price … derived from transfer tax" ($0.55 per $500, less liens assumed), stored with that label and the raw cell text. Derived $/land SF uses the GIS polygon when the parcel is on the South Coast, else assessor acreage; $/building SF only when the county gives SF.
- *Arm's-length flag:* a priced DEED/DEEDTT at 100% reappraisable. Anything else (no price, DIE/MOB/other documents, partial interests) is kept but flagged, and the Comps page hides it by default.
- *Verification:* hand-read reference sales (`tests/reference/sales_reference.json`) must parse identically whenever their window is read (gated as `sales_reference`). Live tests re-read them and check that the assessor detail page shows a transfer on or after the sale date. A grid column change raises an error rather than misreading columns.
- *Load:* about 70 pages per window at ~2 requests/second; windows that ended 120+ days ago are cached (`actions/cache`), so nightly runs re-read only the last year.
- *Why:* the only free primary source of recorded sale prices in the county. Its limit is that the search is residential-only, so office, retail and industrial sales still need submitted comps or CMBS (D-15, D-16). It has no unit counts, rents or NOI, so no cap rates come from it.
- *Supersedes nothing;* adds to D-06 (no free rent/NOI source) a free source of prices.

**D-18 (2026-12-05), Accepted (owner-approved).** Zillow Research indexes are added as **market context**, an owner-approved exception to the primary-sources rule (CLAUDE.md). LoopNet stays excluded (its terms prohibit scraping; CLAUDE.md).
- *Data:* ZORI all homes + multifamily (ZIP, city, county, metro), ZORI multifamily (metro only; Zillow doesn't publish it smaller) and ZHVI all homes mid-tier smoothed and seasonally adjusted (ZIP, city, county, metro), filtered to Santa Barbara County and the "Santa Maria, CA" metro. Each region keeps the latest value (with raw text), month, 1-year and 5-year change, and 10 years of monthly series.
- *Display:* the parcel card shows ZIP values (falling back to city, then county) plus metro multifamily rent. The Comps page has a regional table with rent trend lines. Everything is labeled "Zillow's modeled indexes … not comps", with attribution and a link, per Zillow's terms. ZHVI is called "typical home value", not median (Zillow's guidance).
- *Refresh:* a HEAD request each night; files are re-downloaded (streamed, filtered) only when Last-Modified changes, which is monthly. Extracts are cached in `actions/cache`.
- *Verification:* hand-read values must agree within 2% (`zillow_reference`), reported but **not gated**, because Zillow revises smoothed history. A changed header raises an error. Live tests check the county and metro files.
- *Why:* the owner asked for it. It's free and attributable, and gives rent and value trends where no primary source exists.
- *Consequences:* the data is modeled and residential-weighted. It isn't used in grid math or as comps.

**D-19 (2026-12-05), Accepted.** County recorded sales and CMBS loan records go into the comparison grid as **facts, not rents**.
- *Fact row:* a new row ("Recorded sale / CMBS loan") shows any sale or loan linked to the column's APN, or the record loaded into the column, with a source link and its basis ("transfer-tax price"; "lender underwriting, not a sale").
- *Picker:* the per-column picker offers submitted comps (with rent), CMBS records of the grid's property type, and arm's-length county sales of the grid's type. Loading a record sets the name and APN, and prefills **age** from year built when known. It never fills rent, so the IREM math still requires each comp's rent and keeps flagging "No rent entered".
- *CMBS de-duplication:* rows describing the same loan in several deals (same property, same UW NOI and appraised value) are merged, keeping the most complete, newest row and listing the other deals in `also_in`. A different NOI or value (e.g. a refinance) stays a separate record.
- *IDs:* CMBS `cmbs-<sha1(filing URL|property)>`; sales `sale-<APN>-<date>` (a numeric suffix for same-day repeats), so saved grids keep working across rebuilds.
- *Why:* sale and loan records describe value and income, not rent. Keeping them out of the rent math preserves the IREM method (D-11) while still putting them beside the comps.

**D-20 (2026-12-05), Accepted.** Rate per square foot is shown from primary sources only, each figure labeled by source and basis:
- *Lease rate:* submitted lease comps, effective rent if given, else base (annual $/SF; multifamily $/unit/month).
- *Revenue:* CMBS **underwritten EGI** ÷ net rentable SF (annual $/SF; per unit/room for unit-measured properties), labeled as lender underwriting that includes reimbursements and other income. It's a proxy for gross rent, not an asking rate. The parser now reads underwritten and most-recent EGI and expenses, and flags any record where UW EGI − expenses ≠ UW NOI (beyond $5 or 0.1%).
- *Also:* CMBS UW NOI/SF and appraised value/SF, sale $/building SF (submitted and county sales) and $/land SF (county sales; GIS polygon, else acreage).
- *Display:* the Comps page has a "Rate per square foot" table of medians by property type (n and range shown); the CMBS table, parcel card and grid record row show per-SF (or per-unit) figures.

**D-21 (2026-12-05), Accepted.** No free primary source exists for **commercial** year built or building SF; it isn't built.
- *Checked:* the assessor detail page (no characteristics) and the county assessor parcel master on the City of Santa Barbara GIS portal (`AccelaParcelMasterTestOct2026`, ~57k South Coast parcels). In that layer, year built is filled for only about 12 single-story office, 7 multi-story office, 7 retail and 4 warehouse parcels, and building SF is sparser still, while single-family and condo parcels are almost all filled. The county Recent Sales search fills year built and SF only for houses and condos.
- *Sources that stay:* CMBS (year built, NRA) for loan-backed properties and the submitted comp form.
- *Privacy rule:* that parcel master also contains **owner names and mailing addresses**. Any future adapter on it must request explicit non-personal `outFields` only (never `*`), and owner data is never fetched or published.
- *Next:* the same layer (and the city's AUD/ODDS layers) carries city **zoning** and general-plan designation by APN, the next build target.

**D-22 (2026-12-05), Accepted.** City of Santa Barbara zoning comes from the City's GIS portal parcel master (`AccelaParcelMasterTestOct2026`, falling back to `AccelaParcelMasterTEST` when the City renames it): `zone`, `luDesignations` (General Plan / Local Coastal Plan designation) and `czJurisdiction`, joined by APN. About 29,000 City parcels are covered.
- *Privacy:* only those four fields (plus APN) are ever requested. `outFields` is explicit, never `*`, and a guard rejects owner/mailing field names, because the layer also holds owner names and mailing addresses (D-21).
- *Verification:* hand-read reference parcels (`tests/reference/zoning_reference.json`: C-G downtown, R-MH, and a Goleta parcel with no City zoning) are gated as `zoning_reference`, and a live test re-reads them. The build reports agreement with the City's AUD Multi-Unit Analysis layer (`meta.zoning.cross_check`; not gated, since the two are maintained separately).
- *Display:* the parcel card shows "Zoning (City of Santa Barbara)", General Plan and Coastal Zone, with a source link to the zoning fields only. The grid has a zoning fact row.
- *Gap:* unincorporated County zoning (County Planning & Development) and the zoning of other cities (Goleta, Carpinteria, Santa Maria, Lompoc…) aren't published as public data services that were found. Those parcels show "outside City zoning data".

**D-23 (2026-12-06), Accepted.** Record linking, build drift checks, and a 10-year sales lookback.
- *Sales lookback:* `SALES_YEARS` now defaults to **10** (was 3, D-17 amended). The county search has data back to at least 2016, and finished windows are cached, so only the first build pays the cost.
- *Repeat sales:* arm's-length sales of the same APN are chained. Each later sale gets `prior_sale` (price, date, years between, annualized change); the change is omitted when the sales are under 6 months apart.
- *Sales ↔ CMBS:* linked by APN, else by normalized street address and city, and stored both ways (`cmbs_ids`, `sale_ids`).
- *Drift:* each build reads the live site's previous `meta.json` and compares source counts (parcels, sales, CMBS, zoning, Zillow ZIPs, ACS tracts, 2027 OZ tracts). A parcel drop of more than 5% **refuses to publish**; any other source dropping more than 20%, or to zero, is a warning. Results are in `meta.drift` and on the data-quality panel. If the live site can't be read, drift is skipped with a note.
- *Why:* more sale comps; repeat sales give a factual appreciation figure for time adjustments; drift catches a broken feed before it replaces good data on the site.

**D-24 (2026-12-06), Accepted.** Records outside the South Coast parcel layer (north county, Carpinteria, some condos) get location facts from the **US Census Geocoder** batch service (free, primary).
- *Method:* sales without a parcel, and CMBS records without an APN, are geocoded by address. Coordinates go through the same TIGER 2010/2020 tract polygons used for parcels, giving tracts, Opportunity Zone status (2018/2027), ACS demographics (site lookup) and distance; the grid also checks the flood zone live at the point. Each record keeps `geo` with match type, matched address and a one-line geocoder URL to re-check.
- *Cache:* by normalized address in `actions/cache`; misses are retried after 90 days.
- *Verification:* three addresses hand-checked in the Census Geocoder (Lompoc, Carpinteria, Santa Maria; tracts from both vintages) are gated as `geocode_reference` whenever the build geocodes them. Match counts and unmatched addresses are in `meta.geocode`.
- *Limits:* a geocoded point is an address-range interpolation, not a parcel; there's no lot size or zoning there.

**D-25 (2026-12-06), Accepted.** The comparison grid helps with the IREM steps (handbook pp. 33–34: select comparables, describe them on common features, adjust) without making judgments for the user.
- *Suggest comps:* ranks candidates of the grid's property type that have a location. Submitted lease comps come first (only they carry rent), then by a score of distance (miles) + 0.4 × years since the transaction (0 for a lease still in force; amended 2026-12-06) + 1.5 × |log size ratio|. The subject's own parcel and already-loaded items are excluded. "Add" loads one into the first empty column (or a new one).
- *Auto-filled objective rows:* age from year built (records, D-19), and retail **trade area income** from the tract's ACS median household income. Auto-filled cells are listed in the hints. A new fact row, "Near major transit (City)", comes from the City parcel master's `majorTransit` flag (non-personal field).
- *Hints, never applied to the math:* (1) for a submitted lease comp with a date, the change in Zillow's ZORI (ZIP, else county) from the lease month to the latest month, as a suggested time adjustment in $; (2) for a recorded sale, the county median annualized repeat-sale change for that property type (n ≥ 5). Rating-based adjustments stay the user's.

**D-26 (2026-12-06), Accepted.** CMBS monthly asset-level data (Form ABS-EE, Exhibit 102) is attached to CMBS records as `performance`.
- *What's read:* for each deal (CIK from the annex URL, plus deals in `also_in`), the SEC submissions API lists ABS-EE filings. The build reads the latest filing and the ones nearest 12, 24 and 36 months earlier (within 45 days), keeps Santa Barbara County, CA properties, and matches them to records by property name, else by normalized address and city. County subsets are cached per accession.
- *Fields kept:* the servicer's most recent revenue, operating expenses, NOI, NCF and the period they cover (often a partial year; **not annualized**), physical occupancy, latest valuation and date, NOI DSCR, units/rooms or NRA, loan balance, paid-through date, and payment status code. "0" is shown as "current"; other codes are shown as codes, not interpreted.
- *Discovery widened:* FTS queries now also search "<city>, CA" "Underwritten" for 8 county cities. Annex rows with no county column count when the city is a county place.
- *Verification:* the Courtyard Marriott Goleta values in Benchmark 2023-B39's 2026-11-25 ABS-EE (revenue, opex, NOI, occupancy, period, valuation, balance, status, rooms) are always read and gated as `cmbs_monthly_reference`.
- *Limits:* deals from before Nov 2016 have no ABS-EE. Loans that paid off drop out of later filings.

**D-27 (2026-12-06), Accepted.** Federal leases in the county come from GSA's Inventory of Owned and Leased Properties (IOLP) leases spreadsheet on data.gov. The build finds the newest release by reading the dataset page's links, because the file name changes each release (data.gov's old CKAN API now returns 404).
- *Kept:* California rows whose city is a county place: building name, address, rentable SF, available SF, lease number, effective and expiration dates. Records are matched to a parcel by situs when unique, else geocoded (D-24).
- *Rent:* IOLP's documented lease fields have **no annual rent**. If a release includes an annual-rent column, rent per RSF is derived and used as a lease rate (office); otherwise the leases are shown as facts, and the site says the release has no rent. `meta.gsa_leases.has_annual_rent` records which case applied.
- *Grid:* federal leases appear in Suggest comps for office grids and can be loaded; base rent is prefilled only when GSA publishes rent (noted as GSA annual rent ÷ RSF, usually full service).
- *Not gated:* the lease list changes monthly and there's no stable hand-read value; a changed header raises an error.

**D-28 (2026-12-06), Accepted.** A visual check runs after every deploy, and the golden set is mostly hand-verified.
- *Visual check:* `pipeline/visualcheck.py` runs as a `visual-check` job after `live-check` in the Deploy workflow (Playwright + Chromium, free on Actions). It opens the live home page (reference parcel card, data-quality panel), the Comps page (all six tables) and the grid (handbook sample; a subject with Suggest comps). It fails on JavaScript errors, misaligned table rows or label cells not laid out as cells (the PR #12 bug), a missing card or grid, a failing data-quality row, too few sales or CMBS rows, or stale script versions. Like `live-check`, it runs after publishing, so a failure flags the run and needs a fix PR; it doesn't roll back.
- *Golden parcels:* 24 of 26 are now hand-verified (2026-12-06) against the assessor detail page (address, use, jurisdiction, acreage) and, for South Coast parcels, the county GIS layer (address, polygon SF) and FEMA at the centroid. Two stay unverified, with the reason in the notes: 073-150-002, whose address is formatted differently in the GIS layer and on the assessor page, and 155-170-065, which has no street address. The build gate (address, polygon SF) and the live tests now cover 16 South Coast and 8 north county parcels instead of 1 and 1.
- *Expected effect:* land use is reported, not gated (D-10). Its match rate may drop below 100% where the GIS land-use wording differs from the assessor's (for example "Residential Rentals", "Parking Lot"). That's a real wording difference between two county sources, shown as-is.
