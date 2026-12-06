# CRE Research App

A free, GitHub-hosted commercial real estate research tool. It rebuilds parcel, tax, zoning, climate-risk, demographic and comp data from **primary public sources**, and every value can be traced back to the source it came from. It starts with Santa Barbara County, CA.

## Status
Early scaffolding. See [`docs/STATE.md`](docs/STATE.md) for where things stand and [`docs/CHANGELOG.md`](docs/CHANGELOG.md) for history.

## How it works (planned)
1. **Pipeline** (`pipeline/`): Python adapters pull from county GIS, FEMA, Census, CDFI Fund and SEC EDGAR on a schedule in GitHub Actions, and write static data files.
2. **Site** (`site/`): a static site on GitHub Pages that queries those files in the browser. No server and no cost.
3. **Verification** (`tests/`): golden parcels are checked against live primary sources. The match rate for each field is reported, and a drop fails the build.

## Setup
1. Repo settings → Secrets and variables → Actions → add `CENSUS_API_KEY` (free key from https://api.census.gov/data/key_signup.html).
2. Repo settings → Pages → Source: **GitHub Actions**.
3. Push to `main`. The `CI` workflow runs the offline tests, and `Deploy site` publishes `site/` to `https://<org>.github.io/<repo>/`.
4. Run **Actions → Verify against primary sources → Run workflow** to check the golden parcels against live county and FEMA data.

Local run:
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r pipeline/requirements.txt
pytest -m "not live"      # offline tests
pytest -m live            # live checks (needs internet)
```

## Data and licensing
See [`DATA-LICENSES.md`](DATA-LICENSES.md). This repo is public: it holds only data that may be redistributed. Crexi is used only as a guide to which fields to build; we do not scrape it.

## Working with Claude
Claude reads [`CLAUDE.md`](CLAUDE.md) automatically. It updates `docs/STATE.md`, `docs/CHANGELOG.md` and `docs/DECISIONS.md` at the end of each working session.
