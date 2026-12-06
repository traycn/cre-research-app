"""Guards for shared site CSS (offline)."""
import pathlib
import re

SITE = pathlib.Path(__file__).resolve().parent.parent / "site"


def test_no_unscoped_label_class_rule():
    """style.css is loaded by the comps and grid pages, whose table cells use class="label".
    A bare `.label {...}` rule (e.g. display:block) breaks those tables, so it must be scoped."""
    css = (SITE / "style.css").read_text(encoding="utf-8")
    selectors = [s.strip() for block in re.findall(r"([^{}]+)\{", css) for s in block.split(",")]
    assert not [s for s in selectors if re.fullmatch(r"\.label", s)], "scope .label (e.g. label.label)"
