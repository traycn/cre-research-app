"""Post-deploy check of the live site. Run by the Deploy site workflow after each deploy.

Confirms the published site serves the data that was just built: the home page
and grid page load, meta.json matches the build's timestamp (waits for the CDN),
parcel data parses, the quality gate fields read 100%, and known facts for the
reference parcel are present.

Usage: python -m pipeline.livecheck https://<org>.github.io/<repo>/ [--expect-generated-at ISO]
"""
from __future__ import annotations

import argparse
import sys
import time

import requests

REFERENCE_APN = "071-220-016"
GATED = ("present_in_build", "situs1", "polygon_sqft", "tract_2010", "tract_2020", "oz_lists")


def check(base: str, expect_generated_at: str | None, wait_s: int = 600, session=None,
          expect_version: str | None = None) -> list[str]:
    base = base.rstrip("/") + "/"
    s = session or requests.Session()
    s.headers["User-Agent"] = "cre-research-app live check"
    s.headers["Cache-Control"] = "no-cache"
    problems: list[str] = []

    # Wait for the CDN to serve the new build.
    meta = None
    deadline = time.time() + wait_s
    while True:
        try:
            meta = s.get(base + "data/meta.json", params={"t": int(time.time())}, timeout=30).json()
            if not expect_generated_at or meta.get("generated_at") == expect_generated_at:
                break
        except Exception:  # noqa: BLE001 - keep waiting
            pass
        if time.time() > deadline:
            got = meta.get("generated_at") if meta else None
            return [f"Live meta.json generated_at {got!r} never matched the build {expect_generated_at!r}"]
        time.sleep(15)

    for page, marker in (("", "CRE Research"), ("grid.html", "Comparison grid"), ("comps.html", "Comps"),
                         ("grids/catalogs.json", "catalogs"), ("data/comps.json", "["), ("data/cmbs.json", "["), ("data/sales.json", "["), ("data/zillow.json", "{"), ("data/leases_gsa.json", "[")):
        r = s.get(base + page, timeout=30)
        if r.status_code != 200 or marker not in r.text:
            problems.append(f"{page or 'index.html'}: HTTP {r.status_code}, marker {marker!r} {'missing' if r.ok else ''}")

    if expect_version:
        home = s.get(base, params={"t": int(time.time())}, timeout=30).text
        if f"app.js?v={expect_version}" not in home:
            problems.append(f"index.html does not load app.js?v={expect_version} (stale page or unstamped assets)")

    parcels = s.get(base + "data/parcels.json", timeout=60).json()
    if len(parcels) != meta.get("parcel_count"):
        problems.append(f"parcels.json has {len(parcels)} rows; meta says {meta.get('parcel_count')}")
    ref = next((p for p in parcels if p["a"] == REFERENCE_APN), None)
    if not ref:
        problems.append(f"Reference parcel {REFERENCE_APN} missing")
    elif not (ref.get("s") == "5320 OVERPASS RD" and ref.get("t20") == "003001"):
        problems.append(f"Reference parcel facts changed: {ref}")

    q = s.get(base + "data/quality.json", timeout=30).json()
    for k in GATED:
        f = q["fields"].get(k, {})
        if f.get("compared") and f.get("matched") != f.get("compared"):
            problems.append(f"Live quality {k}: {f.get('matched')}/{f.get('compared')}")
    if meta.get("oz", {}).get("2027", {}).get("period") != "2027-01-01 through 2036-12-31":
        problems.append("Live meta.json missing the 2027 Opportunity Zone list")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("--expect-generated-at")
    ap.add_argument("--wait", type=int, default=600)
    ap.add_argument("--expect-version")
    a = ap.parse_args(argv)
    problems = check(a.base, a.expect_generated_at, a.wait, expect_version=a.expect_version)
    for p in problems:
        print(f"::error::Live check: {p}")
    print("Live check passed" if not problems else f"Live check failed ({len(problems)} problems)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
