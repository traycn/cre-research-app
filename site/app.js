/* CRE Research: static search over the nightly parcel build, plus live lookups
   (parcel outline from the county GIS layer, flood zone from FEMA). */
(() => {
  "use strict";

  const PARCEL_LAYER = "https://services3.arcgis.com/hMpg7vsYb74pEKjX/ArcGIS/rest/services/ParcelBaseMap/FeatureServer/0/query";
  const FEMA_LAYER = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query";
  const ASSESSOR_PAGE = "https://sbcassessor.com/Assessor/details.aspx?apn=";
  const SQFT_PER_ACRE = 43560;
  const MAX_RESULTS = 25;

  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v, d = 0) => (v == null || isNaN(v) ? null : Number(v).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d }));
  const digits = (s) => String(s || "").replace(/\D/g, "");

  let parcels = [];
  let index = [];
  let byApn = new Map();
  let meta = null;
  let cmbsByApn = new Map();
  let salesByApn = new Map();
  let zillow = null;
  let map = null;
  let shapeLayer = null;
  let openSeq = 0;

  const parcelQueryUrl = (apn, extra = {}) => {
    const p = new URLSearchParams({ where: `APN='${apn}'`, outFields: "APN,Situs1,Situs2,Acreage,Shape__Area", returnGeometry: "false", f: "json", ...extra });
    return `${PARCEL_LAYER}?${p}`;
  };
  const femaQueryUrl = (x, y) => {
    const p = new URLSearchParams({
      geometry: JSON.stringify({ x, y, spatialReference: { wkid: 4326 } }),
      geometryType: "esriGeometryPoint", spatialRel: "esriSpatialRelIntersects",
      outFields: "FLD_ZONE,ZONE_SUBTY,SFHA_TF", returnGeometry: "false", f: "json",
    });
    return `${FEMA_LAYER}?${p}`;
  };

  // ---------- loading ----------
  async function loadJson(path) {
    const r = await fetch(path, { cache: "no-cache" });
    if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
    return r.json();
  }

  async function init() {
    try {
      const [p, m, q] = await Promise.all([loadJson("data/parcels.json"), loadJson("data/meta.json"), loadJson("data/quality.json").catch(() => null)]);
      parcels = p; meta = m;
      byApn = new Map(parcels.map((x) => [x.a, x]));
      index = parcels.map((x) => ({ d: digits(x.a), t: `${x.s} ${x.c}`.toLowerCase() }));
      const built = new Date(meta.generated_at);
      $("status").textContent = `${num(parcels.length)} parcels · data built ${built.toLocaleString()}`;
      $("coverage").textContent = `Coverage: ${meta.coverage}`;
      $("q").disabled = false;
      $("q").focus();
      if (q) renderQuality(q);
      loadJson("data/cmbs.json").then((rs) => { rs.forEach((r) => { if (r.apn) cmbsByApn.set(r.apn, [...(cmbsByApn.get(r.apn) || []), r]); }); routeFromHash(); }).catch(() => {});
      loadJson("data/sales.json").then((rs) => { rs.forEach((r) => { if (r.apn) salesByApn.set(r.apn, [...(salesByApn.get(r.apn) || []), r]); }); routeFromHash(); }).catch(() => {});
      loadJson("data/zillow.json").then((z) => { zillow = z; routeFromHash(); }).catch(() => {});
      if (meta.warnings && meta.warnings.length) $("status").textContent += ` · ${meta.warnings.length} build warning(s)`;
      routeFromHash();
    } catch (err) {
      $("status").textContent = `Could not load parcel data (${err.message}). The nightly build may not have run yet.`;
    }
  }

  // ---------- search ----------
  function search(raw) {
    const q = raw.trim().toLowerCase();
    if (q.length < 2) return [];
    const qd = digits(q);
    const apnLike = /^[\d\s-]+$/.test(q) && qd.length >= 3;
    const tokens = q.split(/\s+/).filter(Boolean);
    const out = [];
    for (let i = 0; i < index.length && out.length < 400; i++) {
      const it = index[i];
      if (apnLike ? it.d.startsWith(qd) : tokens.every((t) => it.t.includes(t))) out.push(parcels[i]);
    }
    out.sort((a, b) => {
      if (apnLike) return a.a.localeCompare(b.a);
      const as = a.s.toLowerCase().startsWith(tokens[0]) ? 0 : 1;
      const bs = b.s.toLowerCase().startsWith(tokens[0]) ? 0 : 1;
      return as - bs || a.s.localeCompare(b.s, "en", { numeric: true });
    });
    return out;
  }

  function renderResults(list, query) {
    const ul = $("results");
    if (!query.trim()) { ul.innerHTML = ""; return; }
    if (!list.length) {
      ul.innerHTML = `<li><button disabled><span>No matching South Coast parcels. North county and Carpinteria aren't covered yet.</span></button></li>`;
      return;
    }
    ul.innerHTML = list.slice(0, MAX_RESULTS).map((p) =>
      `<li><button data-apn="${esc(p.a)}"><span>${esc(p.s || "(no situs address)")}, ${esc(p.c)}</span><span class="r-apn">${esc(p.a)}</span></button></li>`
    ).join("") + (list.length > MAX_RESULTS ? `<li><button disabled><span class="muted">${num(list.length - MAX_RESULTS)} more. Keep typing to narrow.</span></button></li>` : "");
  }

  // Best guess of grid type from county land use; the user can change it in the grid.
  function guessType(lu) {
    const s = String(lu || "").toUpperCase();
    if (/INDUST|WAREHOUSE|MANUFACT|STORAGE|NURSER|GREENHOUSE/.test(s)) return "industrial";
    if (/STORE|RETAIL|SHOPPING|RESTAURANT|SERVICE STATION|MARKET|BANK/.test(s)) return "retail";
    if (/APARTMENT|MULTI|DUPLEX|TRIPLEX|FOURPLEX|UNITS/.test(s)) return "multifamily";
    return "office";
  }

  // ---------- card ----------
  function field(label, valueHtml, srcUrl, note) {
    return `<dt>${esc(label)}</dt><dd>${valueHtml}${srcUrl ? ` <a class="src" href="${esc(srcUrl)}" target="_blank" rel="noopener">source</a>` : ""}${note ? `<span class="note">${esc(note)}</span>` : ""}</dd>`;
  }

  function ozStatus(p, key) {
    const oz = meta && meta.oz && meta.oz[key];
    if (!oz) return null;
    const t = key === "2027" ? p.t20 : p.t10;
    if (!t) return { oz, tract: null, yes: null };
    return { oz, tract: "06083" + t, yes: oz.tracts.includes(t) };
  }

  function openParcel(apn, pushHash = true) {
    const p = byApn.get(apn);
    if (!p) return;
    const demoField = () => {
      const A = meta && meta.acs;
      const d = A && p.t20 && A.tracts[p.t20];
      if (!d) return field("Tract demographics", "—", null, A ? "No ACS data for this tract" : "Demographics not in this build");
      const c = A.county || {};
      const money0 = (v) => (v == null ? "n/a" : "$" + num(v));
      const pct = (v) => (v == null ? "n/a" : num(v, 1) + "%");
      const html = `Pop. ${d.population == null ? "n/a" : num(d.population)} · Median HH income ${money0(d.median_household_income)}` +
        ` · Median age ${d.median_age ?? "n/a"} · Renters ${pct(d.renter_pct)} · Vacancy ${pct(d.vacancy_pct)} · Unemployment ${pct(d.unemployment_pct)}`;
      const note = `${A.survey}, 2020 tract 06083${p.t20}. County: median HH income ${money0(c.median_household_income)}, renters ${pct(c.renter_pct)}, unemployment ${pct(c.unemployment_pct)}.`;
      return field("Tract demographics", html, A.source_url, note);
    };
    // Zillow market indexes for the parcel's ZIP (falls back to city, then county). Context, not comps.
    const marketField = () => {
      if (!zillow || !zillow.regions) return field("Market context (Zillow)", "—", null, "Zillow data not in this build");
      const R = zillow.regions || {};
      const zip = (String(p.c || "").match(/\b(9\d{4})\s*$/) || [])[1];
      const city = String(p.c || "").split(",")[0].trim().toLowerCase();
      const cityReg = Object.values(R.city || {}).find((c) => c.name.toLowerCase() === city);
      const county = Object.values(R.county || {})[0], metro = Object.values(R.metro || {})[0];
      const pick = (k) => [[R.zip && R.zip[zip], `ZIP ${zip}`], [cityReg, cityReg && cityReg.name], [county, "county"]].find(([r]) => r && r[k] && r[k].latest != null) || [null, null];
      const chg = (s) => [s.yoy_pct != null ? `${s.yoy_pct > 0 ? "+" : ""}${s.yoy_pct}% 1-yr` : "", s.five_yr_pct != null ? `${s.five_yr_pct > 0 ? "+" : ""}${s.five_yr_pct}% 5-yr` : ""].filter(Boolean).join(", ");
      const part = (k, label, money) => { const [r, where] = pick(k); if (!r) return ""; const s = r[k]; return `${label} ${money(s.latest)} <span class="muted">(${esc(where)}, ${esc(s.month)}${chg(s) ? "; " + chg(s) : ""})</span>`; };
      const rent = part("zori_all", "Typical rent", (v) => "$" + num(v) + "/mo");
      const value = part("zhvi", "Typical home value", (v) => "$" + num(v));
      const mf = metro && metro.zori_mf && metro.zori_mf.latest != null ? `Multifamily rent (metro) $${num(metro.zori_mf.latest)}/mo <span class="muted">(${esc(metro.zori_mf.month)}${chg(metro.zori_mf) ? "; " + chg(metro.zori_mf) : ""})</span>` : "";
      const html = [rent, mf, value].filter(Boolean).join("<br>") || "—";
      return field("Market context (Zillow)", html, zillow.source_page, `${zillow.attribution} Modeled indexes for context, not comps.`);
    };
    const zoningField = () => {
      const Z = meta && meta.zoning;
      if (!Z) return field("Zoning", "—", null, "City zoning not in this build");
      const src = `${Z.source}/query?${new URLSearchParams({ where: `${Z.fields_requested[0]}='${p.a}'`, outFields: Z.fields_requested.join(","), returnGeometry: "false", f: "json" })}`;
      if (!p.z) return field("Zoning", "—", null, "Outside the City of Santa Barbara's zoning data. County (unincorporated) and other cities' zoning isn't published as public data yet; check with the jurisdiction.");
      return field("Zoning (City of Santa Barbara)", `<strong>${esc(p.z)}</strong>${p.gp ? ` · General Plan: ${esc(p.gp)}` : ""}${p.cz ? " · Coastal Zone" : ""}`, src,
        "City parcel master (zoning fields only). Verify with City Planning before relying on it.");
    };
    const saleFields = () => (salesByApn.get(p.a) || []).slice(0, 3).map((r) => field("Recorded sale (county)",
      `${r.est_sale_price != null ? "$" + num(r.est_sale_price) : "no price"}${r.price_per_land_sf_polygon != null ? ` ($${num(r.price_per_land_sf_polygon, 2)}/land SF)` : r.price_per_land_sf != null ? ` ($${num(r.price_per_land_sf, 2)}/land SF)` : ""}${r.price_per_building_sf != null ? ` · $${num(r.price_per_building_sf, 2)}/bldg SF` : ""} · ${esc(r.sale_date)} · ${esc(r.property_use)}${r.problems && r.problems.length ? ` <span class="muted">(${esc(r.problems.join("; "))})</span>` : ""}`,
      r.assessor_url, "County Recent Sales search; price estimated from transfer tax." +
        (r.prior_sale ? ` Previous sale $${num(r.prior_sale.price)} on ${r.prior_sale.date}${r.prior_sale.annualized_pct != null ? ` (${r.prior_sale.annualized_pct > 0 ? "+" : ""}${r.prior_sale.annualized_pct}%/yr)` : ""}.` : "") +
        (r.cmbs_ids && r.cmbs_ids.length ? " Also has a CMBS loan record." : "")));
    const ozField = (key) => {
      const st = ozStatus(p, key);
      const label = key === "2027" ? "Opportunity Zone (2027–2036)" : "Opportunity Zone (2018)";
      if (!st) return field(label, "—", null);
      const val = st.yes === null ? "—" : st.yes ? `<strong>Yes</strong>` : "No";
      const note = st.tract ? `${st.oz.tract_vintage} census tract ${st.tract}. ${st.oz.period}.` : "No tract assigned";
      return field(label, `${val} <a class="src" href="${esc(st.oz.source_notice)}" target="_blank" rel="noopener">${esc(st.oz.notice_name)}</a>`, st.oz.source_list, note);
    };
    const seq = ++openSeq;
    $("results").innerHTML = "";
    $("card").hidden = false;
    $("c-address").textContent = p.s || "(no situs address)";
    $("c-city").textContent = p.c;
    $("c-apn").textContent = p.a;

    const gisUrl = parcelQueryUrl(p.a);
    const acreSf = p.ac ? p.ac * SQFT_PER_ACRE : null;
    const fields = [
      field("Lot size (GIS)", p.sf ? `${num(p.sf)} SF <span class="muted">(${num(p.sf / SQFT_PER_ACRE, 2)} ac)</span>` : "—", gisUrl, "Area of the county parcel polygon"),
      field("Assessor acreage", p.ac ? `${num(p.ac, 2)} ac <span class="muted">(${num(acreSf)} SF)</span>` : "—", gisUrl, p.ac ? "Recorded by the assessor" : "Not recorded (common for condo units)"),
      zoningField(),
      field("County land use", p.lu ? esc(p.lu) : "—", meta.sources[1].url ? `${meta.sources[1].url}?${new URLSearchParams({ where: `apn='${p.a}'`, outFields: "apn,landUse", returnGeometry: "false", f: "json" })}` : null),
      field("Flood zone (FEMA)", `<span id="c-flood" class="muted">checking…</span>`, p.x != null ? femaQueryUrl(p.x, p.y) : null),
      ozField("2027"),
      ozField("2018"),
      demoField(),
      marketField(),
      ...saleFields(),
      ...(cmbsByApn.get(p.a) || []).map((r) => field("CMBS loan record",
        `UW NOI $${num(r.uw_noi)} · appraised $${num(r.appraised_value)}${r.uw_noi_to_appraised_value_pct != null ? ` (${r.uw_noi_to_appraised_value_pct}%)` : ""}${r.occupancy_pct != null ? ` · occupancy ${r.occupancy_pct}%` : ""}` +
        (r.uw_egi_per_sf != null ? `<br>Revenue $${num(r.uw_egi_per_sf, 2)}/SF/yr · NOI $${num(r.uw_noi_per_sf, 2)}/SF · value $${num(r.appraised_value_per_sf, 0)}/SF`
          : r.uw_egi_per_unit != null ? `<br>Revenue $${num(r.uw_egi_per_unit)} per ${String(r.size_basis || "unit").toLowerCase().replace(/s$/, "")}/yr · value $${num(r.appraised_value_per_unit)} per ${String(r.size_basis || "unit").toLowerCase().replace(/s$/, "")}` : ""),
        r.source_url, `${r.property_name}, ${r.deal}, filed ${r.filed}${r.appraisal_date ? `; appraisal ${r.appraisal_date}` : ""}. Lender underwriting, not a sale.` +
          ((p0) => p0 && p0.financials_reported !== false ? ` Latest servicer report (${p0.financials_start || "?"} to ${p0.financials_end || "?"}): NOI $${num(p0.noi)}, revenue $${num(p0.revenue)}${p0.occupancy_pct != null ? `, occupancy ${p0.occupancy_pct}%` : ""}.` : "")((r.performance || []).slice(-1)[0]))),
      field("Coordinates", p.x != null ? `${p.y.toFixed(5)}, ${p.x.toFixed(5)}` : "—", null),
    ];
    $("c-fields").innerHTML = fields.join("");

    const flags = [];
    if (p.ac && p.sf && Math.abs(acreSf - p.sf) / p.sf > 0.10) {
      flags.push(`Assessor acreage and GIS polygon differ by ${num(Math.abs(acreSf - p.sf) / p.sf * 100, 0)}%. Lot size depends on which county field you use.`);
    }
    if (!p.lu) flags.push("No county land use on record for this parcel.");
    const oz18 = ozStatus(p, "2018"), oz27 = ozStatus(p, "2027");
    if (oz18 && oz27 && oz18.yes !== null && oz27.yes !== null && oz18.yes !== oz27.yes) {
      flags.push(oz27.yes ? "Becomes an Opportunity Zone on 2027-01-01 (not in the 2018 list)." : "In a 2018 Opportunity Zone but not in the 2027–2036 list. Check IRS Notice 2026-40 for transition rules.");
    }
    $("c-flags").innerHTML = flags.map((f) => `<div class="flag">${esc(f)}</div>`).join("");

    $("c-links").innerHTML =
      `<a href="${ASSESSOR_PAGE}${digits(p.a)}" target="_blank" rel="noopener">Assessor record (values, last transfer, jurisdiction) ↗</a>` +
      `<a href="#apn=${esc(p.a)}">Link to this parcel</a>` +
      `<a href="grid.html?subject=${esc(p.a)}&type=${guessType(p.lu)}">Open as subject in comparison grid</a>`;

    if (pushHash && location.hash !== `#apn=${p.a}`) history.replaceState(null, "", `#apn=${p.a}`);
    loadFlood(p, seq);
    loadShape(p, seq);
    $("card").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function loadFlood(p, seq) {
    const el = () => $("c-flood");
    if (p.x == null) { el().textContent = "No centroid"; return; }
    try {
      const r = await fetch(femaQueryUrl(p.x, p.y));
      const j = await r.json();
      if (seq !== openSeq) return;
      if (j.error) throw new Error(j.error.message);
      const a = j.features && j.features[0] && j.features[0].attributes;
      if (!a) { el().textContent = "Not mapped by FEMA at this point"; return; }
      const sfha = a.SFHA_TF === "T";
      el().className = "";
      el().innerHTML = `Zone ${esc(a.FLD_ZONE)}${a.ZONE_SUBTY ? ` <span class="muted">· ${esc(a.ZONE_SUBTY.toLowerCase())}</span>` : ""}${sfha ? ` <span class="muted">· in special flood hazard area</span>` : ""}`;
    } catch (e) {
      if (seq === openSeq) el().textContent = "FEMA lookup failed. Try the source link.";
    }
  }

  async function loadShape(p, seq) {
    if (!window.L) return;
    if (!map) {
      map = L.map("map", { scrollWheelZoom: false });
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      }).addTo(map);
    }
    if (shapeLayer) { shapeLayer.remove(); shapeLayer = null; }
    if (p.x != null) map.setView([p.y, p.x], 18);
    setTimeout(() => map.invalidateSize(), 50);
    try {
      const r = await fetch(parcelQueryUrl(p.a, { returnGeometry: "true", outSR: "4326", f: "geojson" }));
      const gj = await r.json();
      if (seq !== openSeq || !gj.features || !gj.features.length) throw new Error("no shape");
      shapeLayer = L.geoJSON(gj, { style: { color: "#1f5fbf", weight: 2, fillOpacity: 0.15 } }).addTo(map);
      map.fitBounds(shapeLayer.getBounds(), { maxZoom: 19, padding: [20, 20] });
    } catch (e) {
      if (seq === openSeq && p.x != null) shapeLayer = L.circleMarker([p.y, p.x], { radius: 7, color: "#1f5fbf" }).addTo(map);
    }
  }

  // ---------- quality ----------
  function renderQuality(q) {
    const labels = {
      present_in_build: "Golden parcels found in build",
      situs1: "Street address matches",
      polygon_sqft: "Lot SF within ±2%",
      land_use: "Land use matches assessor page",
      tract_2010: "2010 census tract matches Census geocoder",
      tract_2020: "2020 census tract matches Census geocoder",
      oz_lists: "OZ lists match IRS notices (2018, 2027)",
      cmbs_reference: "CMBS parser matches hand-read filing",
      sales_reference: "County sales match hand-read rows",
      zillow_reference: "Zillow values within 2% of hand-read",
      geocode_reference: "Geocoded addresses land in Census Geocoder tracts",
      cmbs_monthly_reference: "CMBS monthly parser matches hand-read filing",
      zoning_reference: "City zoning matches hand-read parcels",
    };
    $("q-rows").innerHTML = Object.entries(q.fields).map(([k, f]) => {
      const rate = f.match_rate == null ? "—" : `${num(f.match_rate * 100, 0)}%`;
      const reported = Array.isArray(q.gated) && !q.gated.includes(k);
      const cls = f.match_rate == null ? "" : f.match_rate >= 0.95 ? "rate-good" : reported ? "rate-warn" : "rate-bad";
      return `<tr><td>${esc(labels[k] || k)}${reported ? ' <span class="muted small">(reported, doesn\'t block publishing)</span>' : ""}</td><td>${f.compared}</td><td>${f.matched}</td><td class="${cls}">${rate}</td></tr>`;
    }).join("");
    $("q-summary").textContent = `Each build is checked against hand-verified parcels in tests/golden_parcels.csv. Last check: ${new Date(q.generated_at).toLocaleString()}.`;
    const c = q.consistency;
    $("q-consistency").textContent =
      `All ${num(c.parcels)} parcels · no assessor acreage: ${num(c.acreage_zero_or_missing)} · ` +
      `acreage differs from GIS polygon by >10%: ${num(c.acreage_vs_polygon_gap_over_10pct)} of ${num(c.acreage_vs_polygon_compared)} · ` +
      `no county land use: ${num(c.missing_land_use)}` +
      (c.missing_tract_2020 != null ? ` · no 2020 tract: ${num(c.missing_tract_2020)}` : "");
    const d = meta && meta.drift;
    if (d && d.checks && d.checks.length) {
      const bad = d.checks.filter((x) => x.level !== "ok");
      $("q-consistency").textContent += ` · Compared with the previous live build (${new Date(d.compared_to).toLocaleDateString()}): ` +
        (bad.length ? bad.map((x) => `${x.metric.replace(/_/g, " ")} ${num(x.previous)} → ${num(x.current)}`).join("; ") : `all ${d.checks.length} source counts within limits`);
    }
  }

  // ---------- events ----------
  let timer = null;
  $("q").addEventListener("input", (e) => {
    clearTimeout(timer);
    const v = e.target.value;
    timer = setTimeout(() => renderResults(search(v), v), 120);
  });
  $("q").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const first = $("results").querySelector("button[data-apn]");
      if (first) openParcel(first.dataset.apn);
    }
  });
  $("results").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-apn]");
    if (b) openParcel(b.dataset.apn);
  });
  function routeFromHash() {
    const m = location.hash.match(/apn=([\d-]+)/);
    if (m && byApn.has(m[1])) openParcel(m[1], false);
  }
  window.addEventListener("hashchange", routeFromHash);

  init();
})();
