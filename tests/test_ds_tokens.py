"""Design-system v2 guard: scope (no leakage into un-migrated pages), layer order, contrast, grade vs status separation."""
import re
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "web" / "assets"
CSS = re.sub(r"/\*.*?\*/", "", (ASSETS / "ds.css").read_text(encoding="utf-8"), flags=re.S)
TOK = dict(re.findall(r"--(ds-[\w-]+):\s*([^;]+);", CSS))


def lum(h):
    h = h.strip().lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def ratio(a, b):
    x, y = sorted([lum(a), lum(b)])
    return (y + .05) / (x + .05)


def test_every_selector_is_scoped():
    sels = [s.strip() for block in re.findall(r"([^{}]+)\{", CSS) for s in block.split(",") if not block.strip().startswith("@")]
    assert sels and all(s.startswith("[data-ds]") or s.startswith(".ds-") for s in sels), sels


def test_entry_puts_legacy_below_ds():
    e = (ASSETS / "ds-entry.css").read_text(encoding="utf-8")
    imp = lambda f, layer: re.search(rf'@import url\("{f}(\?v=[0-9a-f]+)?"\) layer\({layer}\)', e).start()   # ?v= = content stamp
    assert e.index("@layer legacy, ds;") < imp("app.css", "legacy") < imp("ds.css", "ds")


def test_text_contrast_aa_on_all_backgrounds():
    for t in ("ds-text", "ds-text-2"):
        for bg in ("ds-surface", "ds-surface-2", "ds-canvas", "ds-line"):
            assert ratio(TOK[t], TOK[bg]) >= 4.5, (t, bg, ratio(TOK[t], TOK[bg]))
    for s in ("ok", "warn", "err", "info", "off"):
        assert ratio(TOK[f"ds-{s}"], TOK[f"ds-{s}-wash"]) >= 4.5, s


def test_grade_scale_ordinal_readable_and_not_status():
    g = [TOK[f"ds-grade-{k}"] for k in "sabcd"]
    assert [lum(x) for x in g] == sorted(lum(x) for x in g), "S must be darkest, D lightest"
    for k in "sabcd":
        assert ratio(TOK[f"ds-grade-{k}"], TOK[f"ds-grade-{k}-fg"]) >= 4.5, k
    status = {TOK[f"ds-{s}"].upper() for s in ("ok", "warn", "err", "info")}
    assert not status & {x.upper() for x in g}


def test_data_palette_fixed_six_without_accent():
    d = [TOK[f"ds-data-{i}"].upper() for i in range(1, 7)]
    assert len(set(d)) == 6 and TOK["ds-accent"].upper() not in d
