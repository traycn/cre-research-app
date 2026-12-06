"""Comparison-grid feature catalogs by property type.

Office follows the IREM Management Plan Handbook sample grid (p. 41).
Industrial, retail and multifamily use the features brokers and developers
compare for those types. Every row has:
  key    stable identifier
  label  display label
  group  section heading in the grid ("" = top block)
  kind   how comps are compared to the subject, which drives the sign rule:
         rating        poor < fair < good < very good < excellent
         lower_better  numeric, lower is superior (e.g. age, load factor)
         higher_better numeric, higher is superior (e.g. clear height)
         text          descriptive only; no automatic sign check
  source where a free primary source can pre-fill it, else "observation"/"document"
"""
from __future__ import annotations

RATING_SCALE = ["poor", "fair", "good", "very good", "excellent"]
# The IREM sample uses "Great"; treat it as "very good" on the handbook's 5-point scale.
RATING_ALIASES = {"great": "very good", "very good": "very good", "vg": "very good", "exc": "excellent"}


def rating_rank(value) -> int | None:
    if value is None:
        return None
    v = str(value).strip().lower()
    v = RATING_ALIASES.get(v, v)
    return RATING_SCALE.index(v) + 1 if v in RATING_SCALE else None


def _row(key, label, group, kind="rating", source="observation"):
    return {"key": key, "label": label, "group": group, "kind": kind, "source": source}


COMMON_TOP = [
    _row("location_access", "Location/accessibility", "", source="observation + GIS distances"),
    _row("age", "Age (years)", "", "lower_better", source="assessor roll / permits"),
    _row("market_presence", "Market presence", "", source="observation + listing history"),
]

CATALOGS: dict[str, list[dict]] = {
    # Mirrors the IREM p. 41 office grid rows.
    "office": COMMON_TOP + [
        _row("exterior", "Exterior", "Building condition"),
        _row("grounds", "Grounds", "Building condition"),
        _row("common_areas", "Common areas", "Building condition"),
        _row("office_space", "Office space", "Building condition"),
        _row("elevators", "Elevators", "Building systems"),
        _row("hvac_efficiency", "HVAC efficiency", "Building systems"),
        _row("after_hours_charge", "After hours charge", "Building systems", "lower_better", "document"),
        _row("life_safety", "Life safety", "Building systems"),
        _row("space_location", "Location", "Available space"),
        _row("floor_plate", "Floor plate", "Available space"),
        _row("window_modulation", "Window modulation", "Available space"),
        _row("parking_type", "Type", "Parking", "text"),
        _row("visitor_space", "Visitor space", "Parking"),
        _row("parking_cost", "Cost to tenant", "Parking", "lower_better", "document"),
    ],
    "industrial": COMMON_TOP + [
        _row("exterior", "Exterior", "Building condition"),
        _row("grounds", "Grounds / truck court", "Building condition"),
        _row("office_finish", "Office finish", "Building condition"),
        _row("clear_height_ft", "Clear height (ft)", "Building specs", "higher_better", "document"),
        _row("dock_doors", "Dock-high doors", "Building specs", "higher_better", "document"),
        _row("grade_doors", "Grade-level doors", "Building specs", "higher_better", "document"),
        _row("truck_court_ft", "Truck court depth (ft)", "Building specs", "higher_better", "document"),
        _row("column_spacing", "Column spacing", "Building specs", "text", "document"),
        _row("power_amps", "Power (amps)", "Building systems", "higher_better", "document"),
        _row("sprinklers", "Sprinklers (e.g. ESFR)", "Building systems"),
        _row("hvac_efficiency", "HVAC", "Building systems"),
        _row("office_pct", "Office %", "Space", "text", "document"),
        _row("yard", "Yard / outdoor storage", "Space"),
        _row("parking_ratio", "Parking ratio (/1,000 SF)", "Parking", "higher_better", "document"),
        _row("freeway_access", "Freeway access", "Location detail", source="GIS distances"),
    ],
    "retail": COMMON_TOP + [
        _row("exterior", "Exterior", "Building condition"),
        _row("common_areas", "Common areas", "Building condition"),
        _row("frontage_visibility", "Frontage / visibility", "Site"),
        _row("signage", "Signage", "Site"),
        _row("traffic_count", "Traffic count (ADT)", "Site", "higher_better", "public traffic counts"),
        _row("anchors_cotenancy", "Anchors / co-tenancy", "Site"),
        _row("endcap", "Endcap / corner", "Space"),
        _row("drive_thru", "Drive-thru", "Space"),
        _row("depth_ft", "Depth (ft)", "Space", "text", "document"),
        _row("parking_ratio", "Parking ratio (/1,000 SF)", "Parking", "higher_better", "document"),
        _row("trade_area_income", "Trade-area median income", "Trade area", "higher_better", "Census ACS"),
    ],
    "multifamily": COMMON_TOP + [
        _row("exterior", "Exterior", "Building condition"),
        _row("grounds", "Grounds", "Building condition"),
        _row("unit_interiors", "Unit interiors", "Building condition"),
        _row("unit_size_sf", "Avg unit size (SF)", "Units", "higher_better", "document"),
        _row("in_unit_laundry", "In-unit washer/dryer", "Units"),
        _row("amenities", "Amenities (pool, fitness)", "Community"),
        _row("utilities_included", "Utilities included", "Community", "text", "document"),
        _row("parking_per_unit", "Parking per unit", "Parking", "higher_better", "document"),
        _row("transit", "Transit access", "Location detail", source="GIS distances"),
    ],
}


# Public-record facts shown at the top of a grid column when it is linked to a parcel (APN).
# They document each property with sourced values; they are not used in the rent math.
FACT_ROWS = [
    {"key": "address", "label": "Address", "source": "County assessor GIS parcel layer"},
    {"key": "lot_sf", "label": "Lot size, GIS polygon (SF)", "source": "County assessor GIS parcel layer"},
    {"key": "acreage", "label": "Assessor acreage (ac)", "source": "County assessor GIS parcel layer"},
    {"key": "land_use", "label": "County land use", "source": "County assessor public parcel layer"},
    {"key": "zoning", "label": "Zoning (City of Santa Barbara)", "source": "City of Santa Barbara parcel master (zoning fields only)"},
    {"key": "flood_zone", "label": "FEMA flood zone", "source": "FEMA National Flood Hazard Layer"},
    {"key": "major_transit", "label": "Near major transit (City)", "source": "City of Santa Barbara parcel master (majorTransit)"},
    {"key": "oz_2018", "label": "Opportunity Zone, 2018 designation", "source": "CDFI Fund list / IRS Notice 2018-48 (2010 tracts)"},
    {"key": "oz_2027", "label": "Opportunity Zone, 2027-2036 designation", "source": "CDFI Fund list / IRS Notice 2026-67 (2020 tracts)"},
    {"key": "tract_population", "label": "Tract population (ACS)", "source": "Census ACS 5-year, 2020 tract"},
    {"key": "tract_income", "label": "Tract median household income (ACS)", "source": "Census ACS 5-year, 2020 tract"},
    {"key": "tract_renter_pct", "label": "Tract renter-occupied % (ACS)", "source": "Census ACS 5-year, 2020 tract"},
    {"key": "records", "label": "Recorded sale / CMBS loan", "source": "County Assessor Recent Sales search (transfer-tax price); SEC EDGAR CMBS Annex A-1"},
    {"key": "distance_mi", "label": "Distance to subject (mi)", "source": "Computed from parcel centroids"},
]
RATING_MAX_AGE_DAYS = 365
