"""Every CSS/JS URL in web/ carries the current content hash (scripts/stamp_assets.py), so new pages never load stale assets."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("stamp", Path(__file__).resolve().parents[1] / "scripts" / "stamp_assets.py")
stamp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stamp)


def test_asset_urls_are_stamped():
    assert stamp.run(write=False) == [], "run: python scripts/stamp_assets.py"


def test_every_app_page_opts_into_ds():
    # app.js reloads once when a page arrives without data-ds (an old cached copy), so every app page must carry it
    for h in stamp.WEB.glob("*.html"):
        t = h.read_text(encoding="utf-8")
        if h.name != "login.html":
            assert 'data-ds="2"' in t and "assets/ds-entry.css?v=" in t, h.name
