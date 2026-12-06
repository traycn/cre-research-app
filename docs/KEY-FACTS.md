# CRE Research App: Key Facts from Research (Santa Barbara County)

As of 2026-12-04. Sources: research report "Crexi Property Data vs. Public Records: Santa Barbara County 25-Parcel Sample" and the earlier single-parcel check of APN 071-220-016.

## Headline findings

- Field-by-field match rates against primary sources were measured on only 1 parcel (APN 071-220-016, 5320 Overpass Rd, Goleta). On that parcel the APN, address, lot size (0.1% off the county polygon) and flood zone matched. Zoning and owner could not be verified.
- For the other 24 sampled parcels, the tools used could not reach the county, FEMA and Census endpoints. That is a tooling gap, not evidence that Crexi is wrong. A plain HTTP client (Python requests or curl, e.g. in GitHub Actions) should be able to reach them.
- Crexi's logged-out data is good for screening only. Lot SF is the most reliable visible field. Zoning, classification, building SF and demographics need independent checks.

## Data problems found on Crexi (build checks for these)

1. **Lot size depends on which county field you read.** The county's own Acreage field is about 10% larger than its own parcel polygon on the reference parcel. Use the polygon area as the reference and store Acreage separately. Crexi's Lot SF vs. Acreage agreed within ±2% on 10 of 12 parcels; failures were 5999 Hollister Ave (+28.7%) and 411 State St (-5.0%).
2. **Stale zoning codes in the City of Santa Barbara.** C2 and CM appear on three records (10 E Figueroa, 127 W Canon Perdido, 630 Chapala). SBMC Table 30.05.010 lists them as previous zones, replaced by C-G and M-C on 2017-10-01 (Title 30-Inland). They may still be valid if the parcel is in the Coastal Zone (Title 28), so confirm against the city map.
3. **Route zoning by jurisdiction, not mailing city.** Some parcels with a Goleta address (e.g. 6290 Hollister Ave, airport land) are in the City of Santa Barbara's jurisdiction. Use the assessor's Jurisdiction field.
4. **Malformed identifiers.** For example, APN "001-420-CA" and the address "1105 MARK AVERPINTERIA" (Carpinteria).
5. **Placeholder values.** These include dates of "1/1/01" and "Building SqFt 00".
6. **Listing building SF differs from record building SF**, by between 1% and 54% (6750 Navigator: 46,430 vs 27,024).
7. **Conflicting classifications.** Examples: Agricultural/Land on IG industrial zoning with 2 buildings; "Land" on a built parcel; a 285,000 SF building on a 213,880 SF lot.
8. **Implausible demographics.** One record shows 11.4M employees within 1 mile next to a population of 26.2k.
9. **Inconsistent masking.** Owner name and acreage are visible on some logged-out records and masked on others.
10. **Comp selection is weak.** Comps for an industrial parcel in Goleta were mostly small buildings in Santa Barbara and Montecito.

## Primary-source endpoints (for the data pipeline)

| Data | Endpoint | Notes |
| --- | --- | --- |
| Parcels: APN, situs, acreage, polygon | `https://services3.arcgis.com/hMpg7vsYb74pEKjX/ArcGIS/rest/services/ParcelBaseMap/FeatureServer/0/query?where=APN%3D%27<APN>%27&outFields=*&returnGeometry=true&outSR=4326&f=pjson` | Worked in a browser. APN format `071-220-016`. No owner field. |
| Assessor detail page | `https://sbcassessor.com/Assessor/details.aspx?apn=<APN without dashes>` | Situs, use description, jurisdiction, acreage, values. No owner name. Check that the returned APN matches the one requested. |
| Assessor mapping layer | `https://services3.arcgis.com/hMpg7vsYb74pEKjX/arcgis/rest/services/AUD_Mapping_May_2023_updatedfields/FeatureServer/0` | Inspect fields. |
| City of Santa Barbara parcels | `https://gisportal.santabarbaraca.gov/server1/rest/services/CitySantaBarbara/MapServer/8` | Inspect for zoning and owner fields. The AccelaParcelMaster layer returned a server error. |
| County open data hub | `https://open-data-cosb-ent.hub.arcgis.com/` | Zoning and land-use layers. Some county planning layers require a token. |
| FEMA flood zone | `https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query?geometry={"x":<lon>,"y":<lat>,"spatialReference":{"wkid":4326}}&geometryType=esriGeometryPoint&spatialRel=esriSpatialRelIntersects&outFields=FLD_ZONE,ZONE_SUBTY,SFHA_TF&returnGeometry=false&f=json` | URL-encode the geometry JSON. The comma-separated point form returned a 500 error once. |
| Census ACS 5-year | `https://api.census.gov/data/2023/acs/acs5?get=NAME,B01003_001E,B19013_001E&for=zip%20code%20tabulation%20area:<ZCTA>&key=<KEY>` | Requests without a key returned "Missing Key". A free API key has reportedly been mandatory since 2026-05-12 (per a Python package's docs, not a Census notice). |
| Census geocoder (parcel to tract) | `geocoding.geo.census.gov` coordinates endpoint, `benchmark=Public_AR_Current&vintage=Current_Current` | The 11-digit tract GEOID is used for the Opportunity Zone lookup. |
| CMBS income data | SEC EDGAR Form ABS-EE asset-level filings | NOI, net rentable SF, occupancy, largest tenants. Free. |

## Owners

- The Santa Barbara County assessor does not publish owner names online. Its GIS metadata says the parcel data is provided "without owner's names or sales data".
- For LLC owners, the CA Secretary of State bizfile search confirms the entity exists, not that it owns the parcel.
- For owner of record, use the Clerk-Recorder grantor-grantee index or an in-person assessor request.

## Opportunity Zones (dated risk)

- The 2018 Santa Barbara County QOZ tracts (from a secondary source) are 06083002101, 002403, 002404, 002502, 002702, 002705 and 002706.
- A new list is reported to take effect 2027-01-01: 06083000900, 002103, 002304, 002408, 002410, 002705 and 002710.
- Neither list has been verified against the CDFI Fund or Treasury. Score against both lists and verify directly.

## Legal

- Crexi's Terms of Service (https://www.crexi.com/tos) prohibit "scraping" and the use of robots or spiders. Use Crexi as a guide to what to build, not as a data source.
- Licensed data (Regrid, First Street, Zoneomics, owner contact data) can't be published in a public repo. Check each county's terms before redistributing its data.

## Related

- Teardown doc: https://claude.ai/artifact/C6ta9qXnoaHphTB1NgvbJJ
