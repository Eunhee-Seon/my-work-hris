"""Stamp ?v=<content hash> on every CSS/JS URL in web/*.html and on ds-entry.css's @imports.

  python scripts/stamp_assets.py          rewrite stamps
  python scripts/stamp_assets.py --check  list stale stamps, exit 1 if any (tests/test_asset_stamps.py runs this)

Why: a browser that kept an old page or script (before assets were served no-cache) can pair new HTML with old JS/CSS, or the
reverse, and the page renders unstyled. With content-hashed URLs a new page always loads the matching files. Hashes ignore
line endings so Windows and Linux checkouts agree.
"""
import hashlib
import re
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
REF = re.compile(r'((?:href|src)="|@import url\(")((?:assets|pages)/[\w.-]+\.(?:css|js)|[\w.-]+\.css)(?:\?v=[0-9a-f]*)?(")')


def _hash(p: Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:10]


def _stamp(path: Path, base: Path, write: bool) -> list[str]:
    with open(path, encoding="utf-8", newline="") as f:   # keep the file's own line endings
        text = f.read()
    new = REF.sub(lambda m: f"{m[1]}{m[2]}?v={_hash(base / m[2])}{m[3]}" if (base / m[2]).exists() else m[0], text)
    if new != text and write:
        path.write_bytes(new.encode("utf-8"))
    return [] if new == text else [str(path.relative_to(WEB))]


def run(write: bool) -> list[str]:
    stale = _stamp(WEB / "assets" / "ds-entry.css", WEB / "assets", write)    # first: its hash depends on its own stamps
    for h in sorted(WEB.glob("*.html")):
        stale += _stamp(h, WEB, write)
    return stale


if __name__ == "__main__":
    check = "--check" in sys.argv
    out = run(write=not check)
    print(("stale: " if check else "stamped: ") + (", ".join(out) or "none"))
    sys.exit(1 if check and out else 0)
