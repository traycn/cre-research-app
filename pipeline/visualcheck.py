"""Render the live site in headless Chromium and check what a person would see (D-28).

Runs after `live-check` in the Deploy workflow (free on GitHub Actions). Fails when a page throws a
JavaScript error, a table's cells stop lining up (the bug fixed in PR #12), the parcel card or grid
doesn't render, or the data-quality panel shows a failing check.

Usage: python -m pipeline.visualcheck --base https://traycn.github.io/cre-research-app/ [--expect-version SHA] [--chrome PATH]
"""
from __future__ import annotations

import argparse
import asyncio
import sys

REF_APN = "071-220-016"
TABLE_JS = """(ids) => ids.map((id) => {
  const t = document.getElementById(id);
  if (!t || !t.rows.length) return {id, missing: true};
  const cols = [...t.rows[0].cells].reduce((s, c) => s + c.colSpan, 0);
  const bad = [...t.rows].slice(1).filter((r) => r.cells.length > 1 && [...r.cells].reduce((s, c) => s + c.colSpan, 0) !== cols).length;
  const notCell = [...t.querySelectorAll('td.label')].filter((td) => getComputedStyle(td).display !== 'table-cell').length;
  return {id, rows: t.rows.length - 1, misaligned: bad, label_not_cell: notCell};
})"""


async def run(base: str, expect_version: str | None = None, chrome: str | None = None) -> list[str]:
    from playwright.async_api import async_playwright
    base = base.rstrip("/") + "/"
    problems: list[str] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=chrome, args=["--no-sandbox"]) if chrome else await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1400, "height": 1000})
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        async def visit(path, wait_for):
            errors.clear()
            await page.goto(base + path, wait_until="load")
            await page.wait_for_selector(wait_for, timeout=30000)
            await page.wait_for_timeout(1500)

        # Home page: parcel card and data-quality panel
        await visit(f"#apn={REF_APN}", "#c-fields dt")
        card = await page.inner_text("#c-fields")
        for needle in ("Lot size (GIS)", "45,207", "Flood zone", "Opportunity Zone"):
            if needle not in card:
                problems.append(f"home: parcel card lacks '{needle}'")
        bad_rates = await page.locator("#q-rows td.rate-bad").count()
        if bad_rates:
            problems.append(f"home: {bad_rates} failing gated check(s) on the data-quality panel")
        if expect_version:
            srcs = await page.evaluate("[...document.scripts].map(s => s.src).join(' ')")
            if f"v={expect_version[:7]}" not in srcs:
                problems.append(f"home: scripts are not version {expect_version[:7]} ({srcs})")
        problems += [f"home: JS error {e}" for e in errors]

        # Comps page: every table renders as a table
        await visit("comps.html", "#sales tr")
        for t in await page.evaluate(TABLE_JS, ["psf", "comps", "sales", "cmbs", "zillow", "gsa"]):
            if t.get("missing"):
                problems.append(f"comps: table #{t['id']} missing or empty")
            elif t["misaligned"] or t["label_not_cell"]:
                problems.append(f"comps: table #{t['id']} has {t['misaligned']} misaligned rows, {t['label_not_cell']} label cells not laid out as cells")
        for tid, minimum in (("sales", 50), ("cmbs", 5)):
            n = await page.locator(f"#{tid} tr").count() - 1
            if n < minimum:
                problems.append(f"comps: only {n} rows in #{tid} (expected at least {minimum})")
        problems += [f"comps: JS error {e}" for e in errors]

        # Grid: handbook sample, then a subject parcel with suggestions
        await visit("grid.html", "#grid tr")
        if (await page.inner_text("#k-avg")).strip() != "$17.50":
            problems.append("grid: IREM sample market rent is not $17.50")
        for t in await page.evaluate(TABLE_JS, ["grid"]):
            if t.get("label_not_cell"):
                problems.append("grid: label cells not laid out as cells")
        await visit(f"grid.html?subject={REF_APN}&type=office", "#fact-s-address")
        await page.wait_for_function("document.getElementById('fact-s-address').innerText.length > 0", timeout=30000)
        if "5320 OVERPASS RD" not in await page.inner_text("#fact-s-address"):
            problems.append("grid: subject facts did not load")
        await page.click("#suggest-btn")
        await page.wait_for_timeout(500)
        if await page.locator("#suggest").is_hidden():
            problems.append("grid: Suggest comps panel did not open")
        problems += [f"grid: JS error {e}" for e in errors]
        await browser.close()
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--expect-version")
    ap.add_argument("--chrome")
    a = ap.parse_args(argv)
    problems = asyncio.run(run(a.base, a.expect_version, a.chrome))
    for pr in problems:
        print(f"::error::Visual check: {pr}")
    print("visual check:", "OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
