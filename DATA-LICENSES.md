# Data sources and licensing

This repo is **public**. Only commit data whose terms allow public redistribution. Update this table when a source is added, and cite its terms.

| Source | Data | Redistribution in public repo | Terms checked | Notes |
| --- | --- | --- | --- | --- |
| Santa Barbara County Assessor parcel layer (ArcGIS) | APN, situs, acreage, parcel polygon | TBD | No | The county publishes parcels "without owner's names or sales data". Check its GIS disclaimer and terms. |
| SB County Assessor detail pages | Use, jurisdiction, values | TBD | No | No owner names online. |
| SB County Assessor Recent Sales search | Sale date, transfer-tax price estimate, use, deed type, % reappraisable (residential uses only) | TBD | No | Published openly by the county; no owner names. Built into `sales.json` on Pages, not committed. Requests paced ~2/s; finalized 6-month windows cached. |
| Zillow Research (ZORI, ZHVI CSVs) | Modeled rent and home-value indexes by ZIP, city, county, metro | Yes, with attribution | Yes (2026-12-05) | "Free for public use … Proper and clear attribution of all data to Zillow is required" (zillowgroup.com/developers/api/public-data/real-estate-metrics). Context only, not comps (D-18). Built into `zillow.json` on Pages, not committed. |
| City and county zoning layers | Zoning codes | TBD | No | |
| FEMA NFHL | Flood zones | Likely yes (federal public data) | No | |
| US Census (ACS, geocoder) | Demographics, tracts | Likely yes (federal public data) | No | API key is a secret; never commit it. |
| CDFI Fund QOZ tract lists (2018, 2027) | Opportunity Zones | Likely yes (federal) | No | Checked against IRS Notices 2018-48 and 2026-67. |
| Census TIGERweb tract boundaries | 2010/2020 tracts | Yes (federal public domain) | No | |
| SEC EDGAR CMBS Annex A-1 (FWP/424B) | NOI, appraised value, occupancy, tenants | Likely yes (public filings) | No | SEC fair access: User-Agent with contact email (`SEC_USER_AGENT` secret), ≤10 req/s; filings cached. |
| User-submitted comps | Rents, NOI, cap rates | Per contributor terms | No | Contributors must grant a license; record the submitter and status. |

**Not allowed in this repo:** Crexi or LoopNet content (their terms prohibit scraping), Regrid, First Street, Zoneomics, Esri, ATTOM/Cotality, and owner phone or email data.
