"""Stamp local script and stylesheet URLs in site/*.html with a version (?v=<id>).

Browsers cache app.js and friends; without a version in the URL a returning
visitor can run old code against new data. Run in the deploy workflow:
    python -m pipeline.stamp site <version>
"""
from __future__ import annotations

import pathlib
import re
import sys

LOCAL_ASSET = re.compile(r'(?P<attr>src|href)="(?P<path>(?!https?:|//)[\w./-]+\.(?:js|css))(?:\?v=[\w.-]+)?"')


def stamp_html(html: str, version: str) -> str:
    return LOCAL_ASSET.sub(lambda m: f'{m["attr"]}="{m["path"]}?v={version}"', html)


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    site, version = pathlib.Path(argv[0]), argv[1]
    for page in site.glob("*.html"):
        page.write_text(stamp_html(page.read_text(encoding="utf-8"), version), encoding="utf-8")
        print(f"stamped {page}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
