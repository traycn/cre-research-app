/* Comps page: lists comps.json (built from GitHub Issue submissions). */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const n0 = (v) => (v == null ? "" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 }));
  const m2 = (v) => (v == null ? "" : "$" + Number(v).toFixed(2));
  let comps = [], meta = null, cmbsRecs = [];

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
        <td class="label">${esc(c.date || "")}</td><td class="label">${esc(c.property_type || "")}</td><td class="label">${esc(c.comp_type || "")}</td>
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

  function renderCmbs() {
    const t = $("f-type").value;
    const typeMap = { office: /office/i, industrial: /industrial|flex|warehouse/i, retail: /retail/i, multifamily: /multifamily/i, land: /land/i };
    const list = cmbsRecs.filter((r) => !t || (typeMap[t] ? typeMap[t].test(r.property_type || "") : t === "other"))
      .sort((a, b) => String(b.filed || "").localeCompare(String(a.filed || "")));
    const pct = (v) => (v == null ? "" : v + "%");
    const head = `<tr><th>Filed</th><th>Property · address</th><th>Type</th><th>Built / renov.</th><th>Size</th><th>Occupancy</th>` +
      `<th>Most recent NOI</th><th>UW NOI</th><th>Appraised value</th><th>UW NOI ÷ value</th><th>Purchase price</th><th>Largest tenant</th><th>Deal</th></tr>`;
    const rows = list.map((r) => `<tr>
      <td class="label">${esc(r.filed || "")}</td>
      <td class="label">${esc(r.property_name || "")}<br><span class="muted">${esc(r.address || "")}, ${esc(r.city || "")}</span>${r.apn ? `<br><a class="src" href="./#apn=${esc(r.apn)}">${esc(r.apn)}</a>` : ""}</td>
      <td class="label">${esc(r.property_type || "")}${r.property_subtype ? `<br><span class="muted">${esc(r.property_subtype)}</span>` : ""}</td>
      <td class="label">${esc(r.year_built || "")}${r.year_renovated && !/NAP|N\/A/i.test(r.year_renovated) ? " / " + esc(r.year_renovated) : ""}</td>
      <td class="num">${n0(r.units)} ${esc(r.unit_of_measure || "")}</td>
      <td class="num">${pct(r.occupancy_pct)}</td>
      <td class="num">${r.most_recent_noi != null ? "$" + n0(r.most_recent_noi) : ""}</td>
      <td class="num">${r.uw_noi != null ? "$" + n0(r.uw_noi) : ""}</td>
      <td class="num">${r.appraised_value != null ? "$" + n0(r.appraised_value) : ""}${r.appraisal_date ? `<br><span class="muted">${esc(r.appraisal_date)}</span>` : ""}</td>
      <td class="num">${pct(r.uw_noi_to_appraised_value_pct)}</td>
      <td class="num">${r.purchase_price ? "$" + n0(r.purchase_price) : ""}</td>
      <td class="label">${esc(r.largest_tenant && !/^(NAP|N\/A)$/i.test(r.largest_tenant) ? r.largest_tenant : "")}</td>
      <td class="label"><a href="${esc(r.source_url)}" target="_blank" rel="noopener">${esc(r.deal || "filing")}</a>${r.missing && r.missing.length ? `<div class="issue warning">not in filing table: ${esc(r.missing.join(", "))}</div>` : ""}</td></tr>`).join("");
    $("cmbs").innerHTML = head + (rows || `<tr><td class="label" colspan="13">No CMBS records${t ? " of this type" : ""}.</td></tr>`);
    const m = meta && meta.cmbs;
    $("cmbs-status").textContent = m ? `${list.length} of ${m.records} records · ${m.filings_searched} filings searched · ${m.matched_to_parcel} matched to a South Coast parcel · retrieved ${new Date(m.retrieved_at).toLocaleDateString()}` : "CMBS data not in this build.";
  }

  ["f-type", "f-comp", "f-verified"].forEach((id) => $(id).addEventListener("change", () => { render(); renderCmbs(); }));
  (async () => {
    try {
      [comps, meta, cmbsRecs] = await Promise.all([load("data/comps.json"), load("data/meta.json"), load("data/cmbs.json").catch(() => [])]);
      if (meta.comps && meta.comps.form) $("submit").href = meta.comps.form;
      render(); renderCmbs();
    } catch (e) { $("status").textContent = "Could not load comps (" + e.message + ")."; }
  })();
})();
