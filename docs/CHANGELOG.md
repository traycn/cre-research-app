# CHANGELOG: CRE Research App

Newest first. Each entry: date, chat topic, what changed, files and commits, follow-ups. Never delete entries; mark them superseded.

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
