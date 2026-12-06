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
  function refresh() {
    const res = E.compute(grid);
    res.comps.forEach((c, i) => {
      const e = c.effective;
      const effEl = $("eff-" + i);
      if (e.reported === null) { effEl.textContent = e.computed === null ? "" : money(e.computed) + " (computed)"; effEl.className = "computed"; }
      else { effEl.textContent = e.reconciles === false ? `parts = ${money(e.computed)}` : ""; effEl.className = "computed" + (e.reconciles === false ? " bad" : ""); }
      $("tot-" + i).textContent = adjFmt(c.total_adjustments);
      $("adjr-" + i).textContent = money(c.adjusted_effective_rent);
    });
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

  // ---------- editing ----------
  function target(ci) { return ci === "s" ? grid.subject : grid.comps[Number(ci)]; }
  $("grid").addEventListener("input", (ev) => {
    const el = ev.target; const ci = el.dataset.ci;
    if (ci === undefined) return;
    const t = target(ci);
    const raw = el.value;
    if (el.dataset.f === "name") t.name = raw;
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
      E.configure(cfg);
      const q = new URLSearchParams(location.search).get("g");
      await start(q ? `grids/${q.replace(/[^a-z0-9_-]/gi, "")}.json` : "grids/irem-sample.json");
    } catch (e) {
      $("grid").innerHTML = `<tr><td class="label">Could not load the grid (${esc(e.message)}).</td></tr>`;
    }
  })();
})();
