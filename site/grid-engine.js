/* Comparison grid engine: JavaScript twin of pipeline/grid.py (IREM handbook pp. 33-34).
   Kept identical in behavior; tests/test_grid.py runs both on the same grids and compares.
   Works in the browser (window.GridEngine) and in Node (module.exports). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.GridEngine = factory();
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  const TOL = 0.005;
  let SCALE = ["poor", "fair", "good", "very good", "excellent"];
  let ALIASES = { great: "very good", "very good": "very good", vg: "very good", exc: "excellent" };
  let CATALOGS = {};
  let MAX_AGE = 365;

  function configure(cfg) {
    if (cfg.rating_scale) SCALE = cfg.rating_scale;
    if (cfg.rating_aliases) ALIASES = cfg.rating_aliases;
    if (cfg.catalogs) CATALOGS = cfg.catalogs;
    if (cfg.rating_max_age_days) MAX_AGE = cfg.rating_max_age_days;
  }
  // Cents, half away from zero, using the shortest decimal form of x (same as Python repr) so both engines agree.
  const r2 = (x) => (Math.abs(x) < 1e-9 ? 0 : (x < 0 ? -1 : 1) * Number(Math.round(Number(Math.abs(x) + "e2")) + "e-2"));
  const num = (v) => (v === null || v === undefined || v === "" || isNaN(Number(v)) ? null : Number(v));
  const money = (x) => "$" + x.toFixed(2);
  const signed = (x) => (x >= 0 ? "+" : "") + x.toFixed(2);

  function ratingRank(v) {
    if (v === null || v === undefined) return null;
    let s = String(v).trim().toLowerCase();
    s = ALIASES[s] || s;
    const i = SCALE.indexOf(s);
    return i < 0 ? null : i + 1;
  }
  function rowsFor(grid) { return grid.rows || CATALOGS[grid.property_type] || []; }

  function effectiveRent(rent) {
    rent = rent || {};
    const base = num(rent.base);
    const conc = num(rent.concessions) || 0, pt = num(rent.pass_throughs) || 0, ti = num(rent.tenant_improvements) || 0;
    const computed = base === null ? null : r2(base - conc + pt + ti);
    const reported = num(rent.effective_reported);
    const used = reported !== null ? reported : computed;
    const reconciles = computed === null || reported === null ? null : Math.abs(computed - reported) <= TOL;
    return { base, concessions: conc, pass_throughs: pt, tenant_improvements: ti, computed, reported, used, reconciles };
  }

  function compare(kind, sv, cv) {
    if (kind === "text") return null;
    let s, c;
    if (kind === "rating") { s = ratingRank(sv); c = ratingRank(cv); }
    else {
      s = num(sv); c = num(cv);
      if (kind === "lower_better" && s !== null && c !== null) { s = -s; c = -c; }
    }
    if (s === null || c === null) return null;
    return (c > s) - (c < s);
  }

  const dayNum = (iso) => Math.floor(Date.parse(iso + "T00:00:00Z") / 864e5);
  function asOf(grid) { return grid.as_of || new Date().toISOString().slice(0, 10); }

  function ratingIssues(name, col, rows, asof) {
    const feats = col.features || {};
    const rated = rows.some((row) => row.kind === "rating" && ![undefined, null, ""].includes((feats[row.key] || {}).value));
    if (!rated) return [];
    const out = [];
    if (!col.rated_by || !col.rated_on) {
      const missing = [["rater", "rated_by"], ["date", "rated_on"]].filter(([, k]) => !col[k]).map(([x]) => x).join(" and ");
      out.push({ level: "warning", comp: name, field: "rated_by", message: `Ratings have no ${missing}; record who inspected and when` });
    }
    if (col.rated_on) {
      const age = dayNum(asof) - dayNum(col.rated_on);
      if (age > MAX_AGE) out.push({ level: "warning", comp: name, field: "rated_on", message: `Ratings are ${age} days old (over 12 months); re-inspect` });
    }
    return out;
  }

  function compute(grid) {
    const rows = rowsFor(grid);
    const subject = grid.subject || {};
    const sf = subject.features || {};
    const issues = [];
    const compsOut = [];
    const asof = asOf(grid);
    issues.push(...ratingIssues(subject.name || "Subject", subject, rows, asof));
    (grid.comps || []).forEach((comp, i) => {
      const name = comp.name || `Comparable ${i + 1}`;
      const eff = effectiveRent(comp.rent);
      if (eff.reconciles === false) {
        issues.push({ level: "error", comp: name, field: "effective_rent",
          message: `Reported effective rent ${money(eff.reported)} does not equal base ${money(eff.base)} - concessions ${money(eff.concessions)} + pass-throughs ${money(eff.pass_throughs)} + tenant-paid improvements ${money(eff.tenant_improvements)} = ${money(eff.computed)}` });
      }
      if (eff.used === null) issues.push({ level: "error", comp: name, field: "effective_rent", message: "No rent entered" });
      let total = 0;
      const feats = comp.features || {};
      rows.forEach((row) => {
        const cell = feats[row.key] || {};
        const adj = num(cell.adj) || 0;
        total += adj;
        const rel = compare(row.kind, (sf[row.key] || {}).value, cell.value);
        if (rel === null) {
          if (adj && row.kind !== "text") issues.push({ level: "warning", comp: name, field: row.key,
            message: `${row.label}: adjustment ${signed(adj)} without comparable ratings for subject and comp` });
          return;
        }
        if (rel > 0 && adj > 0) issues.push({ level: "error", comp: name, field: row.key,
          message: `${row.label}: comp is superior but adjusted upward (${signed(adj)}); should be negative` });
        else if (rel < 0 && adj < 0) issues.push({ level: "error", comp: name, field: row.key,
          message: `${row.label}: comp is inferior but adjusted downward (${signed(adj)}); should be positive` });
        else if (rel === 0 && adj) issues.push({ level: "warning", comp: name, field: row.key,
          message: `${row.label}: rated equal to subject but adjusted ${signed(adj)}` });
      });
      issues.push(...ratingIssues(name, comp, rows, asof));
      total = r2(total);
      const adjusted = eff.used === null ? null : r2(eff.used + total);
      compsOut.push({ name, effective: eff, total_adjustments: total, adjusted_effective_rent: adjusted });
    });
    if ((grid.comps || []).length < 3) issues.push({ level: "warning", comp: null, field: "comps",
      message: `IREM requires at least three comparables; this grid has ${(grid.comps || []).length}` });
    const adj = compsOut.map((c) => c.adjusted_effective_rent).filter((x) => x !== null);
    let market = null;
    if (adj.length) {
      const s = [...adj].sort((a, b) => a - b);
      const mid = Math.floor(s.length / 2);
      const median = s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
      market = { average: r2(adj.reduce((a, b) => a + b, 0) / adj.length), median: r2(median), low: s[0], high: s[s.length - 1], n: adj.length };
    }
    const size = num(subject.rentable_sf) || num(subject.units);
    const gpi = market && size ? r2(market.average * size) : null;
    return { comps: compsOut, market_rent: market, gross_potential_income: gpi, issues,
      errors: issues.filter((x) => x.level === "error").length, warnings: issues.filter((x) => x.level === "warning").length };
  }

  return { configure, compute, effectiveRent, ratingRank, rowsFor, compare };
});
