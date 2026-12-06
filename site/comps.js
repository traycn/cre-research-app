/* Comps page: submitted comps (comps.json), county recorded sales (sales.json) and CMBS loan records (cmbs.json). */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const n0 = (v) => (v == null ? "" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 }));
  const m2 = (v) => (v == null ? "" : "$" + Number(v).toFixed(2));
  let comps = [], meta = null, cmbsRecs = [], sales = [], zillow = null, gsa = [];

  async function load(path) { const r = await fetch(path, { cache: "no-cache" }); if (!r.ok) throw new Error(path + ": " + r.status); return r.json(); }

  function render() {
    const t = $("f-type").value, k = $("f-comp").value, v = $("f-verified").checked;
    const list = comps.filter((c) => (!t || c.property_type === t) && (!k || c.comp_type === k) && (!v || c.verified))
      .sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")));
    const head = `<tr><th>#</th><th>Date</th><th>Type</th><th>Sale/Lease</th><th>Address · APN</th><th>Status</th><th>Bldg SF</th><th>RSF</th>` +
      `<th>Sale price</th><th>$/SF</th><th>NOI</th><th>Cap rate</th><th>Base rent</th><th>Effective rent</th><th>Lease type</th><th>Checks</th></tr>`;
    const rows = list.map((c) => {
      const r = c.rent || {};
      const cap = c.cap_rate != null ? `${c.cap_rate}%${c.cap_basis ? ` <span class="muted">${esc(c.cap_basis.toLowerCase())}</span>` : ""}` :
        c.cap_rate_from_noi != null ? `${c.cap_rate_from_noi}% <span class="muted">from NOI</span>` : "";
      const unit = r.unit === "per unit per month" ? "/unit/mo" : r.unit ? "/SF/yr" : "";
      return `<tr>
        <td class="label"><a href="${esc(c.url)}" target="_blank" rel="noopener">${c.id}</a>${c.verified ? ' <span title="verified by a maintainer">✓</span>' : ""}</td>
        <td class="label date">${esc(c.date || "")}</td><td class="label">${esc(c.property_type || "")}</td><td class="label">${esc(c.comp_type || "")}</td>
        <td class="label">${esc(c.address)}<br><a class="src" href="./#apn=${esc(c.apn || "")}">${esc(c.apn || "no APN")}</a></td>
        <td class="label">${esc(c.status || "")}</td><td class="num">${n0(c.building_sf)}</td><td class="num">${n0(c.rsf)}</td>
        <td class="num">${c.sale_price != null ? "$" + n0(c.sale_price) : ""}</td><td class="num">${m2(c.price_per_sf)}</td>
        <td class="num">${c.noi != null ? "$" + n0(c.noi) : ""}</td><td class="num">${cap}</td>
        <td class="num">${r.base != null ? m2(r.base) + unit : ""}</td><td class="num">${r.effective != null ? m2(r.effective) + unit : ""}</td>
        <td class="label">${esc(r.lease_type || "")}</td>
        <td class="label small">${(c.problems || []).map((p) => `<div class="issue warning">${esc(p)}</div>`).join("")}</td></tr>`;
    }).join("");
    $("comps").innerHTML = head + (rows || `<tr><td class="label" colspan="16">No comps match. ${comps.length ? "" : "None have been submitted yet: use “Submit a comp”."}</td></tr>`);
    $("status").textContent = `${list.length} of ${comps.length} comps shown` + (meta && meta.comps ? ` · ${meta.comps.verified} verified · ${meta.comps.excluded.length} excluded · data built ${new Date(meta.generated_at).toLocaleString()}` : "");
  }

  // Latest monthly servicer figures (ABS-EE, D-26) and the NOI trend across yearly snapshots.
  function perfCell(r) {
    const p = r.performance || [];
    if (!p.length) return `<span class="muted">${r.filed && r.filed >= "2016-11" ? "not found" : "pre-2016 deal"}</span>`;
    const L = p[p.length - 1];
    if (L.financials_reported === false) return `<span class="muted">servicer reported no financials (filed ${esc(L.filed || "")})</span>${L.source_url ? ` <a class="src" href="${esc(L.source_url)}" target="_blank" rel="noopener">ABS-EE</a>` : ""}`;
    const period = L.financials_start && L.financials_end ? `${L.financials_start} to ${L.financials_end}${L.financials_months ? ` (${L.financials_months} mo)` : ""}` : "period not stated";
    const seen = new Set();
    const periods = p.filter((s) => s.noi != null && !seen.has(s.financials_end || s.filed) && seen.add(s.financials_end || s.filed));
    const trend = periods.map((s) => `${(s.financials_end || s.filed || "").slice(0, 7)}: $${n0(s.noi)}${s.financials_months ? ` (${s.financials_months} mo)` : ""}`).join(" → ");
    const status = L.payment_status_code == null ? "" : L.payment_status_code === "0" ? "current" : `payment status code ${esc(L.payment_status_code)}`;
    return `NOI ${L.noi != null ? "$" + n0(L.noi) : "n/a"} · revenue ${L.revenue != null ? "$" + n0(L.revenue) : "n/a"}${L.occupancy_pct != null ? ` · occ. ${L.occupancy_pct}%` : ""}` +
      `<br><span class="muted">${esc(period)}${L.balance != null ? ` · loan $${n0(L.balance)}${status ? ", " + status : ""}` : ""}</span>` +
      (periods.length > 1 ? `<br><span class="muted" title="NOI by reporting period (not annualized)">${esc(trend)}</span>` : "") +
      (L.source_url ? ` <a class="src" href="${esc(L.source_url)}" target="_blank" rel="noopener">ABS-EE</a>` : "");
  }

  function renderCmbs() {
    const t = $("f-type").value;
    const typeMap = { office: /office/i, industrial: /industrial|flex|warehouse/i, retail: /retail/i, multifamily: /multifamily/i, land: /land/i };
    const list = cmbsRecs.filter((r) => !t || (typeMap[t] ? typeMap[t].test(r.property_type || "") : t === "other"))
      .sort((a, b) => String(b.filed || "").localeCompare(String(a.filed || "")));
    const pct = (v) => (v == null ? "" : v + "%");
    const head = `<tr><th>Filed</th><th>Property · address</th><th>Type</th><th>Built / renov.</th><th>Size</th><th>Occupancy</th>` +
      `<th>Most recent NOI</th><th>UW NOI</th><th>Appraised value</th><th>UW NOI ÷ value</th><th>Latest servicer report</th><th>UW revenue /SF/yr</th><th>UW NOI /SF</th><th>Value /SF</th><th>Purchase price</th><th>Largest tenant</th><th>Deal</th></tr>`;
    const rows = list.map((r) => `<tr>
      <td class="label date">${esc(r.filed || "")}</td>
      <td class="label">${esc(r.property_name || "")}<br><span class="muted">${esc(r.address || "")}, ${esc(r.city || "")}</span>${r.apn ? "" : placeFacts(null, r.geo)}${r.apn ? `<br><a class="src" href="./#apn=${esc(r.apn)}">${esc(r.apn)}</a>` : ""}</td>
      <td class="label">${esc(r.property_type || "")}${r.property_subtype ? `<br><span class="muted">${esc(r.property_subtype)}</span>` : ""}</td>
      <td class="label">${esc(r.year_built || "")}${r.year_renovated && !/NAP|N\/A/i.test(r.year_renovated) ? " / " + esc(r.year_renovated) : ""}</td>
      <td class="num">${n0(r.units)} ${esc(r.unit_of_measure || "")}</td>
      <td class="num">${pct(r.occupancy_pct)}</td>
      <td class="num">${r.most_recent_noi != null ? "$" + n0(r.most_recent_noi) : ""}</td>
      <td class="num">${r.uw_noi != null ? "$" + n0(r.uw_noi) : ""}</td>
      <td class="num">${r.appraised_value != null ? "$" + n0(r.appraised_value) : ""}${r.appraisal_date ? `<br><span class="muted">${esc(r.appraisal_date)}</span>` : ""}</td>
      <td class="num">${pct(r.uw_noi_to_appraised_value_pct)}</td>
      <td class="label small">${perfCell(r)}</td>
      <td class="num">${r.uw_egi_per_sf != null ? m2(r.uw_egi_per_sf) : r.uw_egi_per_unit != null ? "$" + n0(r.uw_egi_per_unit) + `<br><span class="muted">per ${esc(singular(r.size_basis))}/yr</span>` : ""}</td>
      <td class="num">${r.uw_noi_per_sf != null ? m2(r.uw_noi_per_sf) : r.uw_noi_per_unit != null ? "$" + n0(r.uw_noi_per_unit) + `<br><span class="muted">per ${esc(singular(r.size_basis))}</span>` : ""}</td>
      <td class="num">${r.appraised_value_per_sf != null ? m2(r.appraised_value_per_sf) : r.appraised_value_per_unit != null ? "$" + n0(r.appraised_value_per_unit) + `<br><span class="muted">per ${esc(singular(r.size_basis || r.unit_of_measure))}</span>` : ""}</td>
      <td class="num">${r.purchase_price ? "$" + n0(r.purchase_price) : ""}</td>
      <td class="label">${esc(r.largest_tenant && !/^(NAP|N\/A)$/i.test(r.largest_tenant) ? r.largest_tenant : "")}</td>
      <td class="label"><a href="${esc(r.source_url)}" target="_blank" rel="noopener">${esc(r.deal || "filing")}</a>${r.missing && r.missing.length ? `<div class="issue warning">not in filing table: ${esc(r.missing.join(", "))}</div>` : ""}${(r.checks || []).map((c) => `<div class="issue warning">${esc(c)}</div>`).join("")}${r.also_in && r.also_in.length ? `<div class="muted small">also in ${r.also_in.map((a) => esc(a.deal)).join(", ")}</div>` : ""}${r.sale_ids && r.sale_ids.length ? `<div class="muted small">${r.sale_ids.length} recorded sale${r.sale_ids.length > 1 ? "s" : ""} of this property</div>` : ""}</td></tr>`).join("");
    $("cmbs").innerHTML = head + (rows || `<tr><td class="label" colspan="17">No CMBS records${t ? " of this type" : ""}.</td></tr>`);
    const m = meta && meta.cmbs;
    $("cmbs-status").textContent = m ? `${list.length} of ${m.records} records · ${m.filings_searched} filings searched · ${m.matched_to_parcel} matched to a South Coast parcel · retrieved ${new Date(m.retrieved_at).toLocaleDateString()}` : "CMBS data not in this build.";
  }

  const singular = (u) => String(u || "unit").toLowerCase().replace(/s$/, "");
  const TYPES = ["office", "industrial", "retail", "multifamily", "land"];
  const CMBS_TYPE = { office: /office/i, industrial: /industrial|flex|warehouse/i, retail: /retail/i, multifamily: /multifamily/i, land: /^land/i };
  function stat(vals) {
    const v = vals.filter((x) => x != null && isFinite(x) && x > 0).sort((a, b) => a - b);
    if (!v.length) return null;
    const mid = v.length >> 1;
    return { median: v.length % 2 ? v[mid] : (v[mid - 1] + v[mid]) / 2, n: v.length, low: v[0], high: v[v.length - 1] };
  }
  function renderPsf() {
    const mf = (t) => t === "multifamily";
    const leases = (t) => comps.filter((c) => c.comp_type === "lease" && c.property_type === t && c.rent);
    const rentVal = (c) => (c.rent.effective != null ? c.rent.effective : c.rent.base);
    const cm = (t) => cmbsRecs.filter((r) => CMBS_TYPE[t].test(r.property_type || ""));
    const rows = [
      ["Lease rate (effective, else base)", "Submitted lease comps; office also GSA federal leases (when GSA publishes rent)", (t) => stat([...leases(t).filter((c) => mf(t) ? c.rent.unit === "per unit per month" : c.rent.unit !== "per unit per month").map(rentVal),
        ...(t === "office" ? gsa.map((r) => r.rent_per_rsf) : [])]), (t) => (mf(t) ? "/unit/mo" : "/SF/yr")],
      ["Revenue (underwritten EGI)", "CMBS loan records: rent + reimbursements + other income, lender underwriting", (t) => stat(cm(t).map((r) => (mf(t) ? (r.uw_egi_per_unit != null ? r.uw_egi_per_unit / 12 : null) : r.uw_egi_per_sf))), (t) => (mf(t) ? "/unit/mo" : "/SF/yr")],
      ["NOI (underwritten)", "CMBS loan records", (t) => stat(cm(t).map((r) => (mf(t) ? r.uw_noi_per_unit : r.uw_noi_per_sf))), (t) => (mf(t) ? "/unit/yr" : "/SF/yr")],
      ["Appraised value", "CMBS loan records", (t) => stat(cm(t).map((r) => (mf(t) ? r.appraised_value_per_unit : r.appraised_value_per_sf))), (t) => (mf(t) ? "/unit" : "/SF")],
      ["Sale price per building SF", "Submitted sale comps and county recorded sales (not shown for land)", (t) => (t === "land" ? null : stat([...comps.filter((c) => c.comp_type === "sale" && c.property_type === t).map((c) => c.price_per_sf),
        ...sales.filter((r) => r.arms_length && r.property_type === t).map((r) => r.price_per_building_sf)])), () => "/SF"],
      ["Sale price per land SF", "County recorded sales (GIS polygon, else acreage)", (t) => stat(sales.filter((r) => r.arms_length && r.property_type === t).map((r) => (r.parcel && r.parcel.sf ? r.price_per_land_sf_polygon : r.price_per_land_sf))), () => "/SF"],
    ];
    const money = (v) => "$" + (v >= 100 ? n0(v) : Number(v).toFixed(2));
    const head = `<tr><th>Rate</th><th>Source</th>${TYPES.map((t) => `<th>${t[0].toUpperCase() + t.slice(1)}</th>`).join("")}</tr>`;
    const body = rows.map(([label, src, fn, unit]) => `<tr><td class="label"><strong>${esc(label)}</strong></td><td class="label small muted">${esc(src)}</td>` +
      TYPES.map((t) => { const s = fn(t); return s ? `<td class="num" title="range ${money(s.low)}–${money(s.high)}">${money(s.median)}<span class="muted">${unit(t)}</span><br><span class="muted">n=${s.n}</span></td>` : `<td class="num muted">—</td>`; }).join("") + `</tr>`).join("");
    $("psf").innerHTML = head + body;
  }

  // Tract and Opportunity Zone status from the parcel (South Coast) or the Census-geocoded point.
  function placeFacts(parcel, geo) {
    const t20 = (parcel && parcel.t20) || (geo && geo.t20);
    if (!t20) return geo && geo.match && geo.x == null ? `<br><span class="muted small">not geocoded</span>` : "";
    const oz = meta && meta.oz && meta.oz["2027"] && meta.oz["2027"].tracts.includes(t20);
    return `<br><span class="muted small">tract ${esc(t20)}${!parcel && geo ? " (geocoded)" : ""}</span>${oz ? ` <span class="small"><strong>OZ 2027</strong></span>` : ""}`;
  }

  function renderGsa() {
    const t = $("f-type").value, k = $("f-comp").value;
    const list = (k === "sale" || (t && t !== "office" && t !== "other")) ? [] : gsa.slice().sort((a, b) => String(b.effective || "").localeCompare(String(a.effective || "")));
    const head = `<tr><th>Building · address</th><th>RSF</th><th>Vacant SF</th><th>Lease start</th><th>Expires</th><th>Annual rent</th><th>Rent /RSF/yr</th><th>Lease #</th></tr>`;
    const rows = list.map((r) => `<tr>
      <td class="label">${esc(r.name || "")}<br><span class="muted">${esc(r.address)}, ${esc(r.city)}</span>${r.apn ? `<br><a class="src" href="./#apn=${esc(r.apn)}">${esc(r.apn)}</a>` : ""}${placeFacts(r.parcel, r.geo)}</td>
      <td class="num">${n0(r.rsf)}</td><td class="num">${n0(r.available_sf)}</td>
      <td class="label date">${esc(r.effective || "")}</td><td class="label date">${esc(r.expiration || "")}</td>
      <td class="num">${r.annual_rent != null ? "$" + n0(r.annual_rent) : `<span class="muted">not published</span>`}</td>
      <td class="num">${m2(r.rent_per_rsf)}</td><td class="label small">${esc(r.lease_number || "")}</td></tr>`).join("");
    $("gsa").innerHTML = head + (rows || `<tr><td class="label" colspan="8">No federal leases${t || k ? " match these filters" : ""}.</td></tr>`);
    const m = meta && meta.gsa_leases;
    $("gsa-status").textContent = m ? `${list.length} of ${m.records} leases · ${m.has_annual_rent ? `${m.with_rent} with rent` : "this GSA release has no annual rent column"} · ${m.release} · retrieved ${new Date(m.retrieved_at).toLocaleDateString()}` : "GSA lease inventory not in this build.";
  }

  function renderSales() {
    const t = $("f-type").value, k = $("f-comp").value, arms = $("f-arms").checked;
    const list = (k === "lease" ? [] : sales).filter((r) => (!t || r.property_type === t) && (!arms || r.arms_length));
    const head = `<tr><th>Sale date</th><th>Address · APN</th><th>Use</th><th>Location</th><th>Est. sale price</th><th>Land SF</th>` +
      `<th>$/land SF</th><th>Bldg SF</th><th>$/bldg SF</th><th>Year built</th><th>Deed</th><th>Checks</th></tr>`;
    const rows = list.map((r) => {
      const poly = r.parcel && r.parcel.sf, landSf = poly || r.land_sf_from_acreage;
      const perLand = poly ? r.price_per_land_sf_polygon : r.price_per_land_sf;
      return `<tr>
      <td class="label date">${esc(r.sale_date || "")}</td>
      <td class="label">${esc(r.address)}<br><span class="muted">${esc(r.city_line || "")}</span><br>` +
        (r.parcel ? `<a class="src" href="./#apn=${esc(r.apn)}">${esc(r.apn)}</a>` : `<span class="src">${esc(r.apn)}</span>`) +
        ` · <a class="src" href="${esc(r.assessor_url)}" target="_blank" rel="noopener">assessor</a></td>
      <td class="label">${esc(r.property_use)}</td><td class="label">${esc(r.location || "")}${placeFacts(r.parcel, r.geo)}</td>
      <td class="num">${r.est_sale_price != null ? "$" + n0(r.est_sale_price) : ""}</td>
      <td class="num">${n0(landSf)}${landSf ? `<br><span class="muted">${poly ? "GIS polygon" : "acreage"}</span>` : ""}</td>
      <td class="num">${m2(perLand)}</td><td class="num">${n0(r.building_sf)}</td><td class="num">${m2(r.price_per_building_sf)}</td>
      <td class="label">${esc(r.year_built || "")}</td>
      <td class="label">${esc(r.doc_type)}${r.pct_reappraisable != null && r.pct_reappraisable < 100 ? ` · ${r.pct_reappraisable}%` : ""}</td>
      <td class="label small">${(r.problems || []).map((p) => `<div class="issue warning">${esc(p)}</div>`).join("")}` +
        (r.prior_sale ? `<div class="muted">prior sale $${n0(r.prior_sale.price)} (${esc(r.prior_sale.date)})${r.prior_sale.annualized_pct != null ? `, ${r.prior_sale.annualized_pct > 0 ? "+" : ""}${r.prior_sale.annualized_pct}%/yr` : ""}</div>` : "") +
        (r.cmbs_ids && r.cmbs_ids.length ? `<div class="muted">has CMBS loan record</div>` : "") + `</td></tr>`;
    }).join("");
    $("sales").innerHTML = head + (rows || `<tr><td class="label" colspan="12">No recorded sales${t || k || arms ? " match these filters" : ""}.</td></tr>`);
    const m = meta && meta.sales;
    $("sales-status").textContent = m ? `${list.length} of ${m.records} sales shown · ${m.arms_length} priced full-interest deeds · ${m.matched_to_parcel} on a South Coast parcel · last ${m.years} years (${m.rows_read.toLocaleString()} county sale rows read) · retrieved ${new Date(m.retrieved_at).toLocaleDateString()}` : "County recorded sales not in this build.";
  }

  function spark(series) {
    const s = (series || []).slice(-60).map((x) => x[1]);
    if (s.length < 2) return "";
    const lo = Math.min(...s), hi = Math.max(...s), w = 90, h = 22;
    const pts = s.map((v, i) => `${(i / (s.length - 1) * w).toFixed(1)},${(h - (hi === lo ? h / 2 : (v - lo) / (hi - lo) * h)).toFixed(1)}`).join(" ");
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><polyline fill="none" stroke="currentColor" stroke-width="1.5" points="${pts}"/></svg>`;
  }

  function renderZillow() {
    if (!zillow || !zillow.regions) { $("zillow").innerHTML = ""; $("z-status").textContent = "Zillow data not in this build."; return; }
    const R = zillow.regions, geo = $("z-geo").value;
    const sign = (v) => (v == null ? "" : `${v > 0 ? "+" : ""}${v}%`);
    const rows = [];
    const metro = Object.values(R.metro || {})[0];
    if (geo === "city") {
      if (metro) rows.push(["Metro (" + metro.name + ")", metro, true]);
      Object.values(R.county || {}).forEach((c) => rows.push([c.name, c]));
      Object.values(R.city || {}).sort((a, b) => a.name.localeCompare(b.name)).forEach((c) => rows.push([c.name, c]));
    } else {
      Object.values(R.zip || {}).sort((a, b) => a.name.localeCompare(b.name)).forEach((z) => rows.push([`${z.name}${z.city ? " · " + z.city : ""}`, z]));
    }
    const cell = (s, money) => s && s.latest != null ? `<td class="num">${money(s.latest)}<br><span class="muted">${s.month}</span></td><td class="num">${sign(s.yoy_pct)}</td><td class="num">${sign(s.five_yr_pct)}</td>` : `<td class="num"></td><td class="num"></td><td class="num"></td>`;
    const head = `<tr><th>Region</th><th>Typical rent (ZORI)</th><th>1-yr</th><th>5-yr</th><th>Rent trend (5 yr)</th><th>Multifamily rent</th><th>Typical home value (ZHVI)</th><th>1-yr</th><th>5-yr</th></tr>`;
    const body = rows.map(([name, r, isMetro]) => `<tr><td class="label">${esc(name)}</td>${cell(r.zori_all, (v) => "$" + n0(v) + "/mo")}<td class="label">${spark(r.zori_all && r.zori_all.series)}</td>` +
      `<td class="num">${isMetro && r.zori_mf && r.zori_mf.latest != null ? "$" + n0(r.zori_mf.latest) + "/mo<br><span class=\"muted\">" + sign(r.zori_mf.yoy_pct) + " 1-yr</span>" : ""}</td>${cell(r.zhvi, (v) => "$" + n0(v))}</tr>`).join("");
    $("zillow").innerHTML = head + (body || `<tr><td class="label" colspan="9">No regions.</td></tr>`);
    const months = [...new Set(zillow.files.map((f) => (f.last_modified || "").slice(5, 16)))].filter(Boolean);
    $("z-status").textContent = `${rows.length} regions · files updated ${months.join(", ") || "n/a"}`;
    $("z-attrib").innerHTML = `${esc(zillow.attribution)} <a href="${esc(zillow.source_page)}" target="_blank" rel="noopener">Zillow Research data</a>. ZORI is Zillow's typical observed market rent (smoothed, $/month); ZHVI is Zillow's typical home value (35th–65th percentile, smoothed, seasonally adjusted). Both are modeled indexes for market context, not comps. Zillow publishes multifamily-only rent for the metro, not for ZIPs or cities.`;
  }

  $("z-geo").addEventListener("change", renderZillow);
  ["f-type", "f-comp", "f-verified", "f-arms"].forEach((id) => $(id).addEventListener("change", () => { render(); renderSales(); renderCmbs(); renderGsa(); }));
  (async () => {
    try {
      [comps, meta, cmbsRecs, sales] = await Promise.all([load("data/comps.json"), load("data/meta.json"),
        load("data/cmbs.json").catch(() => []), load("data/sales.json").catch(() => [])]);
      if (meta.comps && meta.comps.form) $("submit").href = meta.comps.form;
      render(); renderSales(); renderCmbs(); renderPsf();
      load("data/zillow.json").then((z) => { zillow = z; renderZillow(); }).catch(() => renderZillow());
      load("data/leases_gsa.json").then((g) => { gsa = Array.isArray(g) ? g : []; renderGsa(); renderPsf(); }).catch(() => renderGsa());
    } catch (e) { $("status").textContent = "Could not load comps (" + e.message + ")."; }
  })();
})();
