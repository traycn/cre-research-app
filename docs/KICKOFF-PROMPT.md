# Kickoff prompt: paste as the first message of the build chat

> Read the project files 02-STATE.md, 03-CHANGELOG.md, 04-DECISIONS.md, 07-CRE-research-key-facts.md and 06-RESEARCH-REPORT-25-parcels.md first. In the repo, keep the state files as /docs/STATE.md, /docs/CHANGELOG.md and /docs/DECISIONS.md. Confirm the current state in a few lines, then:
>
> Build the scaffolding for my commercial real estate research app so it runs and is hosted **at zero cost on GitHub** in my organization, starting with **Santa Barbara County, CA**.
>
> **Hosting and architecture**
> - Confirm against GitHub's current documentation what the free organization plan allows: Pages from public vs. private repos, site and file size limits, Actions minutes, and terms on commercial use. Then design within those limits.
> - Use a static-first design. A scheduled GitHub Actions pipeline pulls public data and writes it as files (Parquet, DuckDB or SQLite, PMTiles). A static site on GitHub Pages queries those files in the browser (DuckDB-WASM, MapLibre). No paid services; the only secret is a free Census API key.
> - Set it up as a template repo (`/pipeline`, `/site`, `/tests`, `/docs`, workflows, LICENSE, DATA-LICENSES.md, README with setup steps) that a colleague can fork and deploy.
>
> **Data, from primary sources only**
> - Write one adapter per source, keyed on county FIPS + APN, storing the raw value, normalized value, source URL and retrieval date for every field. Sources:
>   - Santa Barbara County assessor parcel layer (ArcGIS REST)
>   - assessor detail pages
>   - city and county zoning layers, routed by the assessor's jurisdiction field
>   - FEMA NFHL flood zones
>   - Census ACS and the Census geocoder
>   - CDFI Fund Opportunity Zone tract lists, both 2018 and the list effective January 1, 2027
>   - SEC EDGAR CMBS ABS-EE filings for NOI, rentable SF, occupancy and tenants
> - Mark any field that needs licensed data (owner contacts, Regrid enrichments, First Street climate scores, Zoneomics zoning) as "out of scope for the free build" and list which vendor would supply it.
> - Add a comp submission flow (a GitHub Issue form or pull-request CSV template) with a record of who submitted each comp and whether it's asking, closed or verified.
>
> **Verification built into the build**
> - Create a golden set of about 25 parcels across property types and cities (start from the sample in the research report), with values I can check by hand against the source.
> - Add a CI test that queries the live sources, reports a match rate per field (APN/address, lot SF vs. polygon, flood zone, zoning, Opportunity Zone, demographics, classification consistency) and fails if any field drops below a threshold I set.
> - Publish the match-rate report and the data's freshness date on the site.
>
> **Licensing:** for every dataset, say whether it may be redistributed in a public repo, citing the source's terms.
>
> **Skill:** write a Claude skill (SKILL.md) that captures the data-pull-and-verify procedure so I can re-run it, and tell me what it does and doesn't guarantee.
>
> **Done means:** a fresh fork deploys with no paid services, the CI verification passes on the golden parcels, and a CRE broker can look up a Santa Barbara parcel and trace every value to its source.
>
> End with the "Project log update" section as the project instructions describe.
