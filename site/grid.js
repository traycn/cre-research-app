/* Comparison grid page: renders and edits a grid in the IREM p. 41 layout.
   All math lives in grid-engine.js (twin of pipeline/grid.py). */
(() => {
  "use strict";
  const E = window.GridEngine;
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (v) => (v === null || v === undefined ? "" : "$" + Number(v).toFixed(2));
  const adjFmt = (v) => (v === null || v === undefined ? "" : (v < 0 ? "-$" : "$") + Math.abs(v).toFixed(2));
  let cfg = null, grid = null, source = null;

  const RENT_ROWS = [
    ["base", "Base rental rate"], ["concessions", "- Concessions"], ["pass_throughs", "+ Exp. pass-throughs"],
    ["tenant_improvements", "+ Tenant-paid improv."], ["effective_reported", "= Effective rent"],
  ];

  // ---------- storage (browser-only drafts) ----------
  const draftKey = () => "cre-grid-draft:" + source;
  function saveDraft() { try { localStorage.setItem(draftKey(), JSON.stringify(grid)); } catch (e) { /* storage unavailable */ } }
  function loadDraft() { try { const s = localStorage.getItem(draftKey()); return s ? JSON.parse(s) : null; } catch (e) { return null; } }
  function clearDraft() { try { localStorage.removeItem(draftKey()); } catch (e) { /* ignore */ } }

  // ---------- loading ----------
  async function loadJson(path) { const r = await fetch(path, { cache: "no-cache" }); if (!r.ok) throw new Error(path + ": HTTP " + r.status); return r.json(); }

  // ---------- parcel link: public-record facts per column ----------
  const PARCEL_LAYER = "https://services3.arcgis.com/hMpg7vsYb74pEKjX/ArcGIS/rest/services/ParcelBaseMap/FeatureServer/0/query";
  const LANDUSE_LAYER = "https://gisportal.santabarbaraca.gov/hosting/rest/services/Assessors_Parcels_County_Public/MapServer/0/query";
  const FEMA_LAYER = "https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query";
  const ASSESSOR_PAGE = "https://sbcassessor.com/Assessor/details.aspx?apn=";
  let parcels = null, parcelMeta = null, parcelLoad = null;
  let compsDb = [];
  const compsLoad = loadJson("data/comps.json").then((c) => { compsDb = c; }).catch(() => { compsDb = []; });
  // County recorded sales and CMBS loan records: facts for a column, never rents.
  let salesDb = [], cmbsDb = [], zillow = null, gsaDb = [];
  const recordsLoad = Promise.all([loadJson("data/sales.json").catch(() => []), loadJson("data/cmbs.json").catch(() => []),
    loadJson("data/zillow.json").catch(() => null), loadJson("data/leases_gsa.json").catch(() => [])])
    .then(([s, c, z, g]) => { salesDb = Array.isArray(s) ? s : []; cmbsDb = Array.isArray(c) ? c : []; zillow = z && z.regions ? z : null; gsaDb = Array.isArray(g) ? g : []; });
  const CMBS_TYPE = { office: /office/i, industrial: /industrial|flex|warehouse/i, retail: /retail/i, multifamily: /multifamily/i };
  const n0 = (v) => Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 });
  function saleText(r) {
    const land = r.price_per_land_sf_polygon != null ? r.price_per_land_sf_polygon : r.price_per_land_sf;
    return `Sale ${r.est_sale_price != null ? "$" + n0(r.est_sale_price) : "(no price)"}${land != null ? ` ($${land.toFixed(2)}/land SF)` : ""} · ${r.sale_date} · ${r.property_use}`;
  }
  function cmbsText(r) {
    const bits = [`CMBS: UW NOI ${r.uw_noi != null ? "$" + n0(r.uw_noi) : "n/a"}`, `appraised ${r.appraised_value != null ? "$" + n0(r.appraised_value) : "n/a"}` +
      (r.uw_noi_to_appraised_value_pct != null ? ` (${r.uw_noi_to_appraised_value_pct}%)` : "")];
    if (r.uw_egi_per_sf != null) bits.push(`revenue $${r.uw_egi_per_sf.toFixed(2)}/SF/yr, NOI $${r.uw_noi_per_sf != null ? r.uw_noi_per_sf.toFixed(2) : "n/a"}/SF`);
    if (r.occupancy_pct != null) bits.push(`occupancy ${r.occupancy_pct}%`);
    if (r.year_built) bits.push(`built ${r.year_built}`);
    if (r.units) bits.push(`${n0(r.units)} ${r.unit_of_measure || ""}`.trim());
    const L = (r.performance || []).slice(-1)[0];
    if (L && L.noi != null && L.financials_reported !== false) bits.push(`latest servicer NOI $${n0(L.noi)} for ${L.financials_start || "?"} to ${L.financials_end || "?"}${L.occupancy_pct != null ? `, occupancy ${L.occupancy_pct}%` : ""}`);
    return bits.join(" · ") + (r.filed ? ` (filed ${r.filed})` : "");
  }
  function recordsFor(col) {
    const out = [], seen = new Set();
    const addSale = (r) => { if (r && !seen.has(r.id)) { seen.add(r.id); out.push({ text: saleText(r), url: r.assessor_url, note: "county, transfer-tax price" }); } };
    const addCmbs = (r) => { if (r && !seen.has(r.id)) { seen.add(r.id); out.push({ text: cmbsText(r), url: r.source_url, note: "lender underwriting, not a sale" }); } };
    const ref = col.record_ref;
    if (ref && ref.kind === "gsa") {
      const r = gsaDb.find((x) => x.id === ref.id);
      if (r) out.push({ text: `Federal lease ${r.lease_number || ""}: ${n0(r.rsf)} RSF, ${r.effective || "?"} to ${r.expiration || "?"}${r.rent_per_rsf ? `, $${r.rent_per_rsf}/RSF/yr` : ", rent not published"}`, url: ref.url, note: "GSA IOLP" });
    }
    if (ref && ref.kind === "sale") addSale(salesDb.find((r) => r.id === ref.id));
    if (ref && ref.kind === "cmbs") addCmbs(cmbsDb.find((r) => r.id === ref.id));
    const apn = normApn(col.apn);
    if (apn) {
      salesDb.filter((r) => r.apn === apn).slice(0, 2).forEach(addSale);
      cmbsDb.filter((r) => r.apn === apn).forEach(addCmbs);
    }
    return out;
  }
  const normApn = (s) => { const d = String(s || "").replace(/\D/g, ""); return d.length === 9 ? `${d.slice(0, 3)}-${d.slice(3, 6)}-${d.slice(6)}` : null; };
  function loadParcels() {
    if (!parcelLoad) {
      parcelLoad = Promise.all([loadJson("data/parcels.json"), loadJson("data/meta.json")])
        .then(([p, m]) => { parcels = new Map(p.map((x) => [x.a, x])); parcelMeta = m; })
        .catch(() => { parcels = new Map(); parcelMeta = null; });
    }
    return parcelLoad;
  }
  const qs = (o) => new URLSearchParams(o).toString();
  function miles(a, b) {
    if (!a || !b || a.x == null || b.x == null) return null;
    const R = 3958.8, rad = Math.PI / 180;
    const dLat = (b.y - a.y) * rad, dLon = (b.x - a.x) * rad;
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.y * rad) * Math.cos(b.y * rad) * Math.sin(dLon / 2) ** 2;
    return Math.round(2 * R * Math.asin(Math.sqrt(h)) * 100) / 100;
  }
  function ozFacts(p) {
    const out = {};
    const oz = (parcelMeta && parcelMeta.oz) || {};
    [["2018", "t10"], ["2027", "t20"]].forEach(([k, tk]) => {
      if (!oz[k] || !p[tk]) return;
      out["oz_" + k] = `${oz[k].tracts.includes(p[tk]) ? "Yes" : "No"} (tract 06083${p[tk]})`;
      out["oz_" + k + "_source"] = oz[k].source_notice;
    });
    return out;
  }
  function acsFacts(p) {
    const A = parcelMeta && parcelMeta.acs;
    const d = A && p.t20 && A.tracts[p.t20];
    if (!d) return {};
    return {
      tract_population: d.population, tract_income: d.median_household_income, tract_renter_pct: d.renter_pct,
      acs_survey: A.survey, acs_source: A.source_url,
    };
  }
  function factsFor(apn) {
    const p = parcels && parcels.get(apn);
    if (!p) return { not_found: true, sources: { assessor: ASSESSOR_PAGE + apn.replace(/-/g, "") } };
    return {
      address: [p.s, p.c].filter(Boolean).join(", "),
      lot_sf: p.sf ?? null, acreage: p.ac ?? null, land_use: p.lu ?? null, x: p.x, y: p.y,
      major_transit: p.z ? (p.mt ? "Yes" : "No") : null,
      zip: (String(p.c || "").match(/\b(9\d{4})\s*$/) || [])[1] || null,
      zoning: p.z ? `${p.z}${p.gp ? " (" + p.gp + ")" : ""}${p.cz ? ", Coastal Zone" : ""}` : null,
      ...ozFacts(p),
      ...acsFacts(p),
      retrieved_at: parcelMeta ? parcelMeta.generated_at : null,
      sources: {
        gis: `${PARCEL_LAYER}?${qs({ where: `APN='${apn}'`, outFields: "APN,Situs1,Situs2,Acreage,Shape__Area", returnGeometry: "false", f: "json" })}`,
        land_use: `${LANDUSE_LAYER}?${qs({ where: `apn='${apn}'`, outFields: "apn,landUse", returnGeometry: "false", f: "json" })}`,
        assessor: ASSESSOR_PAGE + apn.replace(/-/g, ""),
      },
    };
  }
  // Facts for a record outside the South Coast parcel layer, from its Census-geocoded point (D-24).
  function geoFacts(rec) {
    const g = rec.geo;
    const p = { t10: g.t10, t20: g.t20 };
    return {
      geocoded: true,
      address: `${g.matched_address} (geocoded)`, lot_sf: null, acreage: rec.acreage ?? null, land_use: null, x: g.x, y: g.y,
      ...ozFacts(p), ...acsFacts(p),
      retrieved_at: parcelMeta ? parcelMeta.generated_at : null,
      sources: { assessor: rec.assessor_url || null, geocoder: g.check_url },
    };
  }
  function geoRecordFor(apn) {
    return salesDb.find((r) => r.apn === apn && r.geo && r.geo.x != null) || cmbsDb.find((r) => r.apn === apn && r.geo && r.geo.x != null) || null;
  }
  async function linkParcel(col, rec) {
    await loadParcels();
    const apn = normApn(col.apn);
    if (!apn && !(rec && rec.geo && rec.geo.x != null)) { delete col.facts; return; }
    if (apn) col.apn = apn;
    col.facts = apn ? factsFor(apn) : { not_found: true, sources: {} };
    if (col.facts.not_found) {
      const g = rec && rec.geo && rec.geo.x != null ? rec : apn ? geoRecordFor(apn) : null;
      if (g) col.facts = geoFacts(g);
    }
    await floodFor(col);
  }
  async function floodFor(col) {
    if (!col.facts.not_found && col.facts.x != null) {
      const url = `${FEMA_LAYER}?${qs({ geometry: JSON.stringify({ x: col.facts.x, y: col.facts.y, spatialReference: { wkid: 4326 } }), geometryType: "esriGeometryPoint", spatialRel: "esriSpatialRelIntersects", outFields: "FLD_ZONE,ZONE_SUBTY,SFHA_TF", returnGeometry: "false", f: "json" })}`;
      col.facts.sources.flood = url;
      try {
        const j = await (await fetch(url)).json();
        const a = j.features && j.features[0] && j.features[0].attributes;
        col.facts.flood_zone = a ? `Zone ${a.FLD_ZONE}${a.SFHA_TF === "T" ? " (special flood hazard area)" : ""}` : "Not mapped";
        col.facts.flood_checked_at = new Date().toISOString().slice(0, 10);
      } catch (e) { col.facts.flood_zone = null; col.facts.flood_failed = true; }
    }
  }
  // Objective feature rows that public data can fill when empty (D-25): retail trade-area income from ACS.
  function autofill(col) {
    const f = col.facts || {};
    const rows = E.rowsFor(grid).map((r) => r.key);
    col.autofilled = col.autofilled || {};
    if (rows.includes("trade_area_income") && f.tract_income != null) {
      col.features = col.features || {};
      const cell = col.features.trade_area_income = col.features.trade_area_income || {};
      if (cell.value == null || col.autofilled.trade_area_income) { cell.value = f.tract_income; col.autofilled.trade_area_income = "ACS tract median household income"; }
    }
  }
  function updateDistances() {
    const s = grid.subject.facts;
    grid.comps.forEach((c) => { if (c.facts && !c.facts.not_found) c.facts.distance_mi = miles(s, c.facts); });
  }

  function blankGrid(ptype) {
    const comp = (n) => ({ name: `Comparable ${n}`, rent: {}, features: {} });
    return { id: `new-${ptype}`, title: `${ptype[0].toUpperCase() + ptype.slice(1)} Comparison Grid`, property_type: ptype,
      rent_unit: ptype === "multifamily" ? "per unit per month" : "per annual rentable square foot",
      subject: { name: "Subject", features: {} }, comps: [comp(1), comp(2), comp(3)] };
  }

  async function start(value, { useDraft = true } = {}) {
    source = value;
    let g = useDraft ? loadDraft() : null;
    if (!g) g = value.startsWith("new:") ? blankGrid(value.slice(4)) : await loadJson(value);
    grid = g;
    render();
  }

  // ---------- render ----------
  function descInput(row, ci, cell) {
    const v = cell.value ?? "";
    const attrs = `data-ci="${ci}" data-k="${esc(row.key)}" data-f="value"`;
    if (row.kind === "rating") {
      const opts = ["", ...cfg.rating_scale];
      const cur = String(v).toLowerCase();
      const known = opts.includes(cur) || cur === "";
      return `<select ${attrs}>${opts.map((o) => `<option value="${esc(o)}"${o === cur ? " selected" : ""}>${esc(o ? o[0].toUpperCase() + o.slice(1) : "")}</option>`).join("")}${known ? "" : `<option value="${esc(v)}" selected>${esc(v)}</option>`}</select>`;
    }
    const type = row.kind === "text" ? "text" : "number";
    return `<input type="${type}" ${type === "number" ? 'step="any"' : ""} value="${esc(v)}" ${attrs}>`;
  }

  function render() {
    if ([...$("start").options].some((o) => o.value === source)) $("start").value = source;
    $("g-title").textContent = grid.title || "Comparison Grid";
    $("g-unit").textContent = `All figures are ${grid.rent_unit || "per annual rentable square foot"}.`;
    $("subject-size").value = grid.subject.rentable_sf ?? grid.subject.units ?? "";
    const prov = grid.provenance;
    $("provenance").hidden = !prov;
    if (prov) $("provenance").innerHTML = Object.entries(prov).map(([k, v]) => `<div><strong>${esc(k.replace(/_/g, " "))}:</strong> ${esc(v)}</div>`).join("");

    const rows = E.rowsFor(grid);
    const comps = grid.comps;
    let h = "";
    // header
    h += `<tr><th></th><th>Subject</th>${comps.map((_, i) => `<th colspan="2">Comparable ${i + 1}</th>`).join("")}</tr>`;
    h += `<tr><td class="label"><strong>Property name</strong></td><td class="desc"><input data-ci="s" data-f="name" value="${esc(grid.subject.name)}"></td>` +
      comps.map((c, i) => `<td colspan="2"><input data-ci="${i}" data-f="name" value="${esc(c.name)}"></td>`).join("") + `</tr>`;
    // parcel link + public-record facts + rater
    const cols = [["s", grid.subject], ...comps.map((c, i) => [String(i), c])];
    const span = (ci) => (ci === "s" ? "" : ' colspan="2"');
    h += `<tr class="facts"><td class="label"><strong>APN</strong> <span class="muted">(links public records)</span></td>` +
      cols.map(([ci, c]) => `<td${span(ci)}><input data-ci="${ci}" data-f="apn" placeholder="e.g. 071-220-016" value="${esc(c.apn || "")}"></td>`).join("") + `</tr>`;
    const ptype = grid.property_type;
    const sameType = compsDb.filter((x) => !ptype || x.property_type === ptype || !x.property_type);
    const saleOpts = salesDb.filter((r) => r.arms_length && (!ptype || r.property_type === ptype)).slice(0, 300);
    const cmbsOpts = cmbsDb.filter((r) => !ptype || !CMBS_TYPE[ptype] || CMBS_TYPE[ptype].test(r.property_type || ""));
    h += `<tr class="facts"><td class="label">Load a comp (rent) or a record (facts only)</td><td class="shade"></td>` + comps.map((c, i) => {
      const cur = c.comp_ref ? "comp:" + c.comp_ref.id : c.record_ref ? c.record_ref.kind + ":" + c.record_ref.id : "";
      const o = (v, label) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(label)}</option>`;
      const groups = [
        sameType.length ? `<optgroup label="Submitted comps (with rent)">${sameType.map((x) => o("comp:" + x.id, `#${x.id} ${x.address} (${x.comp_type || ""}, ${x.date || ""})`)).join("")}</optgroup>` : "",
        cmbsOpts.length ? `<optgroup label="CMBS loan records (no rent)">${cmbsOpts.map((r) => o("cmbs:" + r.id, `${r.property_name}, ${r.city || ""} (filed ${r.filed || "?"})`)).join("")}</optgroup>` : "",
        saleOpts.length ? `<optgroup label="County recorded sales (no rent)">${saleOpts.map((r) => o("sale:" + r.id, `${r.address}, ${r.city_line.split(",")[0]} · ${r.sale_date} · $${n0(r.est_sale_price)}`)).join("")}</optgroup>` : "",
      ].join("");
      // Keep the loaded item visible even when it isn't in the filtered lists (e.g. a hotel record in an office grid).
      const loaded = cur && !groups.includes(`value="${esc(cur)}"`) ? o(cur, `Loaded: ${c.name || cur}`) : "";
      const ref = c.comp_ref ? ` <a class="src" href="${esc(c.comp_ref.url)}" target="_blank" rel="noopener">${esc(c.comp_ref.status || "source")}${c.comp_ref.verified ? " ✓" : ""}</a>`
        : c.record_ref ? ` <a class="src" href="${esc(c.record_ref.url)}" target="_blank" rel="noopener">record</a>` : "";
      return `<td colspan="2" class="fact"><select data-ci="${i}" data-f="comp_ref"><option value="">${groups || loaded ? "— choose —" : "nothing to load yet"}</option>${loaded}${groups}</select>${ref}</td>`;
    }).join("") + `</tr>`;
    (cfg.fact_rows || []).forEach((fr) => {
      h += `<tr class="facts"><td class="label indent" title="Source: ${esc(fr.source)}">${esc(fr.label)}</td>` +
        cols.map(([ci]) => `<td${span(ci)} class="fact" id="fact-${ci}-${fr.key}"></td>`).join("") + `</tr>`;
    });
    h += `<tr><td class="label">Rated by</td>` + cols.map(([ci, c]) => `<td${span(ci)}><input data-ci="${ci}" data-f="rated_by" placeholder="name" value="${esc(c.rated_by || "")}"></td>`).join("") + `</tr>`;
    h += `<tr><td class="label">Rated on</td>` + cols.map(([ci, c]) => `<td${span(ci)}><input type="date" data-ci="${ci}" data-f="rated_on" value="${esc(c.rated_on || "")}"></td>`).join("") + `</tr>`;
    h += `<tr><td class="gap" colspan="${2 + comps.length * 2}"></td></tr>`;
    // rent block
    RENT_ROWS.forEach(([key, label]) => {
      h += `<tr><td class="label">${esc(label)}</td><td class="shade"></td>` + comps.map((c, i) => {
        const v = (c.rent || {})[key];
        const extra = key === "effective_reported" ? `<span class="computed" id="eff-${i}"></span>` : "";
        return `<td colspan="2" id="${key === "effective_reported" ? "effcell-" + i : ""}"><input class="money" type="number" step="0.01" data-ci="${i}" data-r="${key}" value="${v ?? ""}" placeholder="${key === "effective_reported" ? "computed" : ""}">${extra}</td>`;
      }).join("") + `</tr>`;
    });
    h += `<tr><td class="gap" colspan="${2 + comps.length * 2}"></td></tr>`;
    h += `<tr><th style="text-align:left">Categories</th><th>Description</th>${comps.map(() => `<th>Description</th><th>+/- Adj</th>`).join("")}</tr>`;
    // features
    let group = null;
    rows.forEach((row) => {
      if (row.group && row.group !== group) {
        group = row.group;
        h += `<tr class="group"><td class="label">${esc(group)}:</td><td></td>${comps.map(() => "<td></td><td></td>").join("")}</tr>`;
      }
      const sc = (grid.subject.features || {})[row.key] || {};
      h += `<tr><td class="label${row.group ? " indent" : ""}" title="Source: ${esc(row.source)}">${esc(row.label)}</td><td class="desc">${descInput(row, "s", sc)}</td>` +
        comps.map((c, i) => {
          const cell = (c.features || {})[row.key] || {};
          return `<td class="desc" id="d-${i}-${esc(row.key)}">${descInput(row, i, cell)}</td>` +
            `<td class="adjcell" id="a-${i}-${esc(row.key)}"><input class="adj" type="number" step="0.05" data-ci="${i}" data-k="${esc(row.key)}" data-f="adj" value="${cell.adj ?? ""}"></td>`;
        }).join("") + `</tr>`;
    });
    h += `<tr><td class="gap" colspan="${2 + comps.length * 2}"></td></tr>`;
    h += `<tr class="total"><td class="label">Total rent adjustments</td><td class="shade"></td>${comps.map((_, i) => `<td colspan="2" class="num" id="tot-${i}"></td>`).join("")}</tr>`;
    h += `<tr class="total"><td class="label">Adjusted effective rent</td><td class="shade"></td>${comps.map((_, i) => `<td colspan="2" class="num" id="adjr-${i}"></td>`).join("")}</tr>`;
    h += `<tr class="total"><td class="label">Average adjusted effective rent</td><td class="num" id="avg-cell"></td>${comps.map(() => `<td colspan="2" class="shade"></td>`).join("")}</tr>`;
    $("grid").innerHTML = h;
    refresh();
  }

  // ---------- recompute without re-rendering inputs ----------
  function fillFacts() {
    const cols = [["s", grid.subject], ...grid.comps.map((c, i) => [String(i), c])];
    const link = (url, text) => (url ? ` <a class="src" href="${esc(url)}" target="_blank" rel="noopener">${text || "source"}</a>` : "");
    cols.forEach(([ci, c]) => {
      const f = c.facts || {};
      const S = f.sources || {};
      const set = (key, html) => { const el = $(`fact-${ci}-${key}`); if (el) el.innerHTML = html; };
      const recs = recordsFor(c);
      const recHtml = recs.map((r) => `<div>${esc(r.text)}${link(r.url)} <span class="muted">${esc(r.note)}</span></div>`).join("");
      if (!c.apn && !(f.geocoded && f.x != null)) { (cfg.fact_rows || []).forEach((fr) => set(fr.key, "")); set("records", recHtml); return; }
      set("records", recHtml || `<span class="muted">none found</span>`);
      if (f.not_found) {
        set("address", `<span class="muted">Not in South Coast parcel data</span>${link(S.assessor, "assessor record")}`);
        ["lot_sf", "acreage", "land_use", "zoning", "major_transit", "flood_zone", "oz_2018", "oz_2027", "tract_population", "tract_income", "tract_renter_pct", "distance_mi"].forEach((k) => set(k, ""));
        return;
      }
      set("address", `${esc(f.address || "")}${link(S.assessor, "assessor")}`);
      set("lot_sf", f.lot_sf != null ? `${Number(f.lot_sf).toLocaleString("en-US")}${link(S.gis)}` : "");
      set("acreage", f.acreage ? `${f.acreage}${link(S.gis)}` : `<span class="muted">not recorded</span>`);
      set("major_transit", f.major_transit ? esc(f.major_transit) : `<span class="muted">${f.geocoded ? "" : "outside City data"}</span>`);
      set("zoning", f.zoning ? esc(f.zoning) : `<span class="muted">outside City zoning data</span>`);
      if (f.geocoded) set("lot_sf", `<span class="muted">no parcel outline in the county GIS layer</span>`);
      set("land_use", f.land_use ? `${esc(f.land_use)}${link(S.land_use)}` : `<span class="muted">none on record</span>`);
      set("flood_zone", f.flood_zone ? `${esc(f.flood_zone)}${link(S.flood)}` : f.flood_failed ? `<span class="muted">lookup failed</span>${link(S.flood, "try source")}` : `<span class="muted">${f.x != null ? "checking…" : ""}</span>`);
      set("oz_2018", f.oz_2018 ? `${esc(f.oz_2018)}${link(f.oz_2018_source, "IRS notice")}` : "");
      set("oz_2027", f.oz_2027 ? `${esc(f.oz_2027)}${link(f.oz_2027_source, "IRS notice")}` : "");
      const acsLink = link(f.acs_source, "ACS");
      set("tract_population", f.tract_population != null ? `${Number(f.tract_population).toLocaleString("en-US")}${acsLink}` : "");
      set("tract_income", f.tract_income != null ? `$${Number(f.tract_income).toLocaleString("en-US")}${acsLink}` : "");
      set("tract_renter_pct", f.tract_renter_pct != null ? `${f.tract_renter_pct}%${acsLink}` : "");
      set("distance_mi", ci === "s" ? `<span class="muted">subject</span>` : f.distance_mi != null ? `${f.distance_mi}` : "");
    });
    const asof = grid.subject.facts && grid.subject.facts.retrieved_at;
    $("g-unit").textContent = `All figures are ${grid.rent_unit || "per annual rentable square foot"}.` +
      (asof ? ` Public-record facts from the data build of ${new Date(asof).toLocaleDateString()}; flood zones checked live.` : "");
  }

  function refresh() {
    fillFacts();
    const res = E.compute(grid);
    res.comps.forEach((c, i) => {
      const e = c.effective;
      const effEl = $("eff-" + i);
      if (e.reported === null) { effEl.textContent = e.computed === null ? "" : money(e.computed) + " (computed)"; effEl.className = "computed"; }
      else { effEl.textContent = e.reconciles === false ? `parts = ${money(e.computed)}` : ""; effEl.className = "computed" + (e.reconciles === false ? " bad" : ""); }
      $("tot-" + i).textContent = adjFmt(c.total_adjustments);
      $("adjr-" + i).textContent = money(c.adjusted_effective_rent);
    });
    hints(res);
    const m = res.market_rent;
    $("avg-cell").textContent = m ? money(m.average) : "";
    $("k-avg").textContent = m ? money(m.average) : "—";
    $("k-range").textContent = m ? `${money(m.median)} · ${money(m.low)}–${money(m.high)} (n=${m.n})` : "—";
    $("k-gpi").textContent = res.gross_potential_income === null ? "—" : "$" + Math.round(res.gross_potential_income).toLocaleString("en-US");

    document.querySelectorAll(".cgrid .bad, .cgrid .warn").forEach((el) => { if (!el.classList.contains("computed")) el.classList.remove("bad", "warn"); });
    const idx = new Map();
    grid.comps.forEach((c, i) => { const n = c.name || `Comparable ${i + 1}`; idx.set(n, [...(idx.get(n) || []), i]); });
    res.issues.forEach((x) => {
      (idx.get(x.comp) || []).forEach((i) => {
        const el = x.field === "effective_rent" ? $("effcell-" + i) : $(`a-${i}-${x.field}`);
        if (el) el.classList.add(x.level === "error" ? "bad" : "warn");
      });
    });
    $("issues").innerHTML = res.issues.length
      ? res.issues.map((x) => `<div class="issue ${x.level}"><strong>${x.level === "error" ? "Error" : "Check"}${x.comp ? " · " + esc(x.comp) : ""}:</strong> ${esc(x.message)}</div>`).join("")
      : `<div class="issue ok">All totals reconcile and every adjustment agrees with its ratings.</div>`;
    return res;
  }

  // Load a submitted comp (with rent) or a sale/CMBS record (facts only) into column t.
  function applyPick(t, raw) {
      const [kind, id] = raw.includes(":") ? [raw.slice(0, raw.indexOf(":")), raw.slice(raw.indexOf(":") + 1)] : ["comp", raw];
      if (kind === "gsa") {
        const r = gsaDb.find((x) => x.id === id);
        if (!r) { delete t.record_ref; saveDraft(); render(); return Promise.resolve(); }
        delete t.comp_ref;
        t.name = r.name ? `${r.name} (${r.address})` : r.address;
        t.record_ref = { kind, id, url: (parcelMeta && parcelMeta.gsa_leases && parcelMeta.gsa_leases.source) || null, prefilled: [] };
        if (r.rent_per_rsf) { t.rent = { base: r.rent_per_rsf }; t.record_ref.prefilled.push("base rent (GSA annual rent ÷ RSF; federal leases are usually full service)"); }
        if (r.apn) t.apn = r.apn; else delete t.apn;
        return linkParcel(t, r).then(() => { autofill(t); updateDistances(); saveDraft(); render(); });
      }
      if (kind === "sale" || kind === "cmbs") {
        const r = (kind === "sale" ? salesDb : cmbsDb).find((x) => x.id === id);
        if (!r) { delete t.record_ref; saveDraft(); render(); return Promise.resolve(); }
        delete t.comp_ref;
        t.name = kind === "sale" ? r.address : r.property_name || r.address || t.name;
        t.record_ref = { kind, id, url: kind === "sale" ? r.assessor_url : r.source_url, prefilled: [] };
        const yb = parseInt(r.year_built, 10);
        if (yb > 1700 && E.rowsFor(grid).some((row) => row.key === "age")) {
          t.features = t.features || {};
          t.features.age = { ...(t.features.age || {}), value: new Date().getFullYear() - yb };
          t.record_ref.prefilled.push("age");
        }
        if (r.apn || (r.geo && r.geo.x != null)) {
          if (r.apn) t.apn = r.apn; else delete t.apn;
          return linkParcel(t, r).then(() => { autofill(t); updateDistances(); saveDraft(); render(); });
        }
        delete t.apn; delete t.facts; saveDraft(); render(); return Promise.resolve();
      }
      delete t.record_ref;
      const x = compsDb.find((c) => String(c.id) === id);
      if (!x) { delete t.comp_ref; saveDraft(); render(); return Promise.resolve(); }
      const r = x.rent || {};
      t.name = x.address || t.name;
      t.comp_ref = { id: x.id, url: x.url, status: x.status, verified: x.verified, date: x.date, lease_type: r.lease_type || null };
      t.rent = {};
      ["base", "concessions", "pass_throughs", "tenant_improvements"].forEach((k) => { if (r[k] != null) t.rent[k] = r[k]; });
      if (x.apn) t.apn = x.apn;
      return linkParcel(t).then(() => { autofill(t); updateDistances(); saveDraft(); render(); });
      }

  // ---------- suggested comps (D-25) ----------
  const TYPE_RX = { office: /office/i, industrial: /industrial|flex|warehouse/i, retail: /retail/i, multifamily: /multifamily/i };
  function pointOf(rec) {
    const p = rec.parcel || (rec.apn && parcels && parcels.get(rec.apn));
    if (p && p.x != null) return { x: p.x, y: p.y, sf: p.sf };
    if (rec.geo && rec.geo.x != null) return { x: rec.geo.x, y: rec.geo.y, sf: null };
    return null;
  }
  function candidates() {
    const s = grid.subject.facts;
    if (!s || s.x == null) return null;
    const ptype = grid.property_type, now = Date.now(), out = [];
    const add = (value, label, kind, rec, date, priceText, size, activeUntil) => {
      const pt = pointOf(rec); if (!pt) return;
      const d = miles(s, pt); if (d == null) return;
      // A lease still in force is current, however long ago it started.
      const active = activeUntil && Date.parse(activeUntil) > now;
      const years = active ? 0 : date ? (now - Date.parse(activeUntil || date)) / 3.156e10 : 3;
      const sizeTerm = size && s.lot_sf ? Math.abs(Math.log(size / s.lot_sf)) : 0.5;
      const score = d + 0.4 * Math.max(0, years) + 1.5 * sizeTerm;
      out.push({ value, label, kind, d, date, priceText, score, rec });
    };
    compsDb.filter((c) => !ptype || c.property_type === ptype).forEach((c) =>
      add("comp:" + c.id, `#${c.id} ${c.address}`, c.comp_type === "lease" ? "lease" : "sale comp", c, c.date,
        c.rent && c.rent.base != null ? `$${c.rent.base}` : c.sale_price ? "$" + n0(c.sale_price) : "", c.building_sf || (c.parcel && c.parcel.sf)));
    salesDb.filter((r) => r.arms_length && (!ptype || r.property_type === ptype)).forEach((r) =>
      add("sale:" + r.id, `${r.address}, ${r.city_line.split(",")[0]}`, "recorded sale", r, r.sale_date, r.est_sale_price != null ? "$" + n0(r.est_sale_price) : "", (r.parcel && r.parcel.sf) || r.land_sf_from_acreage));
    if (!ptype || ptype === "office") gsaDb.forEach((r) =>
      add("gsa:" + r.id, `${r.name || "Federal lease"}, ${r.address}, ${r.city}`, r.rent_per_rsf ? "lease" : "federal lease", r, r.effective,
        r.rent_per_rsf ? `$${r.rent_per_rsf}/RSF` : `${n0(r.rsf)} RSF`, r.rsf, r.expiration));
    cmbsDb.filter((r) => !ptype || !TYPE_RX[ptype] || TYPE_RX[ptype].test(r.property_type || "")).forEach((r) =>
      add("cmbs:" + r.id, `${r.property_name}, ${r.city || ""}`, "CMBS loan", r, r.filed, r.uw_egi_per_sf != null ? `$${r.uw_egi_per_sf}/SF rev` : "", null));
    const taken = new Set(grid.comps.map((c) => c.comp_ref ? "comp:" + c.comp_ref.id : c.record_ref ? c.record_ref.kind + ":" + c.record_ref.id : ""));
    const subjApn = normApn(grid.subject.apn);
    return out.filter((c) => !taken.has(c.value) && !(subjApn && c.rec.apn === subjApn))
      .sort((a, b) => (a.kind === "lease" ? 0 : 1) - (b.kind === "lease" ? 0 : 1) || a.score - b.score).slice(0, 12);
  }
  function renderSuggest() {
    const box = $("suggest");
    const list = candidates();
    if (list === null) { box.hidden = false; box.innerHTML = `<strong>Suggest comps:</strong> enter the subject's APN first (it needs a location).`; return; }
    box.hidden = false;
    box.innerHTML = `<strong>Suggested comps for the subject</strong> <span class="muted">(ranked by distance, recency and size; submitted leases first because only they carry rent)</span>` +
      (list.length ? `<table class="cgrid ctable"><tr><th>Kind</th><th>Property</th><th>Date</th><th>Figure</th><th>Distance (mi)</th><th></th></tr>` +
        list.map((c, i) => `<tr><td class="label">${esc(c.kind)}</td><td class="label">${esc(c.label)}</td><td class="label date">${esc(c.date || "")}</td><td class="num">${esc(c.priceText)}</td><td class="num">${c.d.toFixed(2)}</td><td><button type="button" data-sg="${i}">Add</button></td></tr>`).join("") + `</table>`
        : `<div class="muted">No candidates of this property type with a location yet.</div>`) +
      `<div class="small muted">Sales and loan records add facts only; the market-rent math still needs each comp's rent.</div>`;
    box.querySelectorAll("button[data-sg]").forEach((b) => b.addEventListener("click", () => {
      const c = list[Number(b.dataset.sg)];
      let ci = grid.comps.findIndex((x) => !x.comp_ref && !x.record_ref && !x.apn && /^Comparable \d+$/.test(x.name || "") && !Object.keys(x.rent || {}).length);
      if (ci < 0) { grid.comps.push({ name: `Comparable ${grid.comps.length + 1}`, rent: {}, features: {} }); ci = grid.comps.length - 1; }
      applyPick(grid.comps[ci], c.value).then(() => renderSuggest());
    }));
  }

  // ---------- hints (D-25): shown, never applied ----------
  function zoriAt(zip, month) {
    const R = zillow && zillow.regions; if (!R) return null;
    for (const [reg, where] of [[R.zip && R.zip[zip], "ZIP " + zip], [Object.values(R.county || {})[0], "county"]]) {
      const s = reg && reg.zori_all && reg.zori_all.series; if (!s || !s.length) continue;
      const m = new Map(s); const at = m.get(month); const last = s[s.length - 1];
      if (at) return { at, last: last[1], lastMonth: last[0], where };
    }
    return null;
  }
  function hints(res) {
    const out = [];
    grid.comps.forEach((c, i) => {
      const name = c.name || `Comparable ${i + 1}`;
      const eff = res.comps[i] && res.comps[i].effective && res.comps[i].effective.used;
      if (c.comp_ref && c.comp_ref.date && eff != null) {
        const z = zoriAt((c.facts && c.facts.zip) || "", String(c.comp_ref.date).slice(0, 7));
        if (z && z.at) {
          const pct = (z.last / z.at - 1) * 100;
          out.push(`<strong>${esc(name)}:</strong> Zillow's rent index (ZORI, ${esc(z.where)}) changed ${pct >= 0 ? "+" : ""}${pct.toFixed(1)}% from ${esc(String(c.comp_ref.date).slice(0, 7))} to ${esc(z.lastMonth)}. A time adjustment of about ${pct >= 0 ? "+" : "−"}$${Math.abs(eff * pct / 100).toFixed(2)} would bring this comp's effective rent to today.`);
        }
      }
      if (c.record_ref && c.record_ref.kind === "sale") {
        const r = salesDb.find((x) => x.id === c.record_ref.id);
        const rates = salesDb.filter((x) => x.prior_sale && x.prior_sale.annualized_pct != null && x.property_type === (r && r.property_type)).map((x) => x.prior_sale.annualized_pct).sort((a, b) => a - b);
        if (r && rates.length >= 5) {
          const med = rates[rates.length >> 1];
          out.push(`<strong>${esc(name)}:</strong> recorded sale on ${esc(r.sale_date)}. County repeat sales of ${esc(r.property_type)} property rose a median ${med > 0 ? "+" : ""}${med}%/yr (n=${rates.length}); use that to time-adjust its price.`);
        }
      }
      if (c.autofilled && Object.keys(c.autofilled).length) out.push(`<strong>${esc(name)}:</strong> auto-filled ${Object.entries(c.autofilled).map(([k, v]) => `${k.replace(/_/g, " ")} (${v})`).join(", ")}.`);
    });
    if (grid.subject.autofilled && Object.keys(grid.subject.autofilled).length) out.push(`<strong>Subject:</strong> auto-filled ${Object.entries(grid.subject.autofilled).map(([k, v]) => `${k.replace(/_/g, " ")} (${v})`).join(", ")}.`);
    $("hints").innerHTML = out.length ? `<div class="issue ok"><strong>Hints (not applied to the math):</strong></div>` + out.map((h) => `<div class="issue">${h}</div>`).join("") : "";
  }

  // ---------- editing ----------
  function target(ci) { return ci === "s" ? grid.subject : grid.comps[Number(ci)]; }
  $("grid").addEventListener("input", (ev) => {
    const el = ev.target; const ci = el.dataset.ci;
    if (ci === undefined) return;
    const t = target(ci);
    const raw = el.value;
    if (el.dataset.f === "name") t.name = raw;
    else if (el.dataset.f === "rated_by" || el.dataset.f === "rated_on") { if (raw === "") delete t[el.dataset.f]; else t[el.dataset.f] = raw; }
    else if (el.dataset.f === "comp_ref") { applyPick(t, raw); return; }
    else if (el.dataset.f === "apn") {
      t.apn = raw.trim();
      if (!normApn(t.apn)) { delete t.facts; saveDraft(); refresh(); return; }
      linkParcel(t).then(() => { autofill(t); updateDistances(); if (ci === "s" || t.facts) saveDraft(); render(); });
      return;
    }
    else if (el.dataset.r) { t.rent = t.rent || {}; if (raw === "") delete t.rent[el.dataset.r]; else t.rent[el.dataset.r] = Number(raw); }
    else if (el.dataset.k) {
      t.features = t.features || {};
      const cell = t.features[el.dataset.k] = t.features[el.dataset.k] || {};
      if (el.dataset.f === "adj") { if (raw === "") delete cell.adj; else cell.adj = Number(raw); }
      else if (raw === "") delete cell.value;
      else cell.value = el.type === "number" ? Number(raw) : raw;
    }
    saveDraft(); refresh();
  });
  $("grid").addEventListener("change", (ev) => { if (ev.target.tagName === "SELECT") ev.target.dispatchEvent(new Event("input", { bubbles: true })); });
  $("g-title").addEventListener("input", () => { grid.title = $("g-title").textContent.trim(); saveDraft(); });
  $("subject-size").addEventListener("input", (ev) => {
    const key = grid.property_type === "multifamily" ? "units" : "rentable_sf";
    if (ev.target.value === "") delete grid.subject[key]; else grid.subject[key] = Number(ev.target.value);
    saveDraft(); refresh();
  });
  $("start").addEventListener("change", (ev) => start(ev.target.value, { useDraft: false }).then(clearDraft));
  $("suggest-btn").addEventListener("click", renderSuggest);
  $("add-comp").addEventListener("click", () => { grid.comps.push({ name: `Comparable ${grid.comps.length + 1}`, rent: {}, features: {} }); saveDraft(); render(); });
  $("del-comp").addEventListener("click", () => { if (grid.comps.length > 1) { grid.comps.pop(); saveDraft(); render(); } });
  $("print").addEventListener("click", () => window.print());

  // ---------- export ----------
  function download(name, text, type) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type }));
    a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  function csvCell(v) { const s = String(v ?? ""); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; }
  function toCsv() {
    const res = E.compute(grid);
    const rows = E.rowsFor(grid);
    const out = [];
    const names = grid.comps.map((c, i) => c.name || `Comparable ${i + 1}`);
    out.push(["", "Subject", ...names.flatMap((n) => [n, ""])]);
    out.push(["Property name", grid.subject.name || "", ...names.flatMap((n) => [n, ""])]);
    [["Base rental rate", "base"], ["- Concessions", "concessions"], ["+ Exp. pass-throughs", "pass_throughs"],
     ["+ Tenant-paid improv.", "tenant_improvements"], ["= Effective rent", "used"]].forEach(([label, k]) =>
      out.push([label, "", ...res.comps.flatMap((c) => [c.effective[k] ?? "", ""])]));
    out.push(["Recorded sale / CMBS loan", recordsFor(grid.subject).map((r) => r.text).join("; "),
      ...grid.comps.flatMap((c) => [recordsFor(c).map((r) => r.text).join("; "), ""])]);
    out.push(["Categories", "Description", ...names.flatMap(() => ["Description", "+/- Adj"])]);
    let group = null;
    rows.forEach((row) => {
      if (row.group && row.group !== group) { group = row.group; out.push([group + ":"]); }
      const s = ((grid.subject.features || {})[row.key] || {}).value ?? "";
      out.push([(row.group ? "  " : "") + row.label, s, ...grid.comps.flatMap((c) => { const cell = (c.features || {})[row.key] || {}; return [cell.value ?? "", cell.adj ?? ""]; })]);
    });
    out.push(["Total rent adjustments", "", ...res.comps.flatMap((c) => [c.total_adjustments, ""])]);
    out.push(["Adjusted effective rent", "", ...res.comps.flatMap((c) => [c.adjusted_effective_rent ?? "", ""])]);
    out.push(["Average adjusted effective rent", res.market_rent ? res.market_rent.average : ""]);
    out.push([`All figures are ${grid.rent_unit || "per annual rentable square foot"}.`]);
    return out.map((r) => r.map(csvCell).join(",")).join("\n") + "\n";
  }
  const fileBase = () => (grid.id || "comparison-grid").replace(/[^a-z0-9_-]+/gi, "-");
  $("dl-csv").addEventListener("click", () => download(fileBase() + ".csv", toCsv(), "text/csv"));
  $("dl-json").addEventListener("click", () => download(fileBase() + ".json", JSON.stringify(grid, null, 2), "application/json"));
  $("open-json").addEventListener("change", async (ev) => {
    const f = ev.target.files[0]; if (!f) return;
    try {
      const g = JSON.parse(await f.text());
      if (!g.subject || !Array.isArray(g.comps) || !g.property_type) throw new Error("not a grid file");
      source = "file:" + f.name; grid = g; saveDraft(); render();
    } catch (e) { $("issues").innerHTML = `<div class="issue error"><strong>Error:</strong> Could not open that file (${esc(e.message)}).</div>`; }
    ev.target.value = "";
  });

  // ---------- boot ----------
  (async () => {
    try {
      cfg = await loadJson("grids/catalogs.json");
      await Promise.all([compsLoad, recordsLoad]);
      E.configure(cfg);
      const params = new URLSearchParams(location.search);
      const q = params.get("g");
      const subj = normApn(params.get("subject"));
      if (subj) {
        const ptype = (cfg.catalogs[params.get("type")] ? params.get("type") : "office");
        await start("new:" + ptype, { useDraft: false });
        grid.subject.apn = subj;
        await linkParcel(grid.subject);
        autofill(grid.subject);
        if (grid.subject.facts && grid.subject.facts.address) grid.subject.name = grid.subject.facts.address.split(",")[0];
        render(); saveDraft();
      } else {
        await start(q ? `grids/${q.replace(/[^a-z0-9_-]/gi, "")}.json` : "grids/irem-sample.json");
      }
    } catch (e) {
      $("grid").innerHTML = `<tr><td class="label">Could not load the grid (${esc(e.message)}).</td></tr>`;
    }
  })();
})();
