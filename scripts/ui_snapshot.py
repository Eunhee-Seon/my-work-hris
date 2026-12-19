"""UI baseline tool for the design-system migration (screenshots + information inventory + load timing).

  shoot:   python scripts/ui_snapshot.py shoot LABEL [--width 1440] [--roles hrlead,...] [--css legacy|entry|entry+ds]
  compare: python scripts/ui_snapshot.py compare LABEL_A LABEL_B

Runs its own server on a throw-away copy of the DB (live FX off), so nothing local is modified.
Output goes to var/ui_snapshots/LABEL/ (git-ignored). --css entry rewrites each page to load ds-entry.css
instead of app.css (entry+ds also sets <body data-ds="2">) without touching files: a zero pixel diff against
legacy proves ds.css does not leak into un-migrated pages.
"""
import argparse
import json
import os
import re
import shutil
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "var" / "ui_snapshots"
ROLES = ["hrlead", "hradmin", "exec", "manager", "employee"]
PW = "nexora-demo"

INVENTORY_JS = r"""() => {
  const t = e => e.textContent.replace(/\s+/g, ' ').trim();
  const q = s => [...document.querySelectorAll(s)].map(t).filter(Boolean);
  return {heading: q('h1,h2,h3,h4,.sect,legend,summary'), th: q('th'), label: q('label,dt,.field > span'),
          button: q('button'), link: q('.content a'), tab: q('[role=tab],.tabs a,.tabs button'), menu: q('nav.side a'),
          field: [...document.querySelectorAll('input,select,textarea')].map(e => e.name || e.id || e.type)};
}"""


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def pages(db):
    c = sqlite3.connect(db)
    one = lambda q: (c.execute(q).fetchone() or [""])[0]
    param = {
        "employee.html": "?id=NX0001",
        "review.html": "?id=" + one("select review_id from performance_reviews where employee_id='NX0001' order by year desc limit 1"),
        "to.html": "?id=" + one("select requisition_id from requisitions order by 1 limit 1"),
        "round.html": "?id=" + one("select round_id from salary_rounds order by 1 desc limit 1"),
        "compchange.html": "?id=" + one("select comp_id from compensation_history where employee_id='NX0001' order by valid_from desc limit 1"),
    }
    c.close()
    return [(p.name, param.get(p.name, "")) for p in sorted((ROOT / "web").glob("*.html"))]


def shoot(a):
    from playwright.sync_api import sync_playwright
    out = OUT / a.label / str(a.width)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "snap.db"
    shutil.copy(ROOT / a.db, db)
    port = free_port()
    env = {**os.environ, "HRIS_DB": str(db), "HRIS_FX_LIVE": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.2)
    meta = {"css": a.css, "width": a.width, "pages": {}}
    inv = {}

    def rewrite(route):
        if route.request.resource_type != "document":
            return route.continue_()
        r = route.fetch()
        html = r.text().replace("assets/app.css", "assets/ds-entry.css")
        if a.css == "entry+ds":
            html = re.sub(r"<body(?=[\s>])", '<body data-ds="2"', html, count=1)
        route.fulfill(response=r, body=html)

    try:
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome", headless=True)
            for role in ["anon"] + a.roles.split(","):
                ctx = b.new_context(viewport={"width": a.width, "height": 900}, locale="ko-KR")
                page = ctx.new_page()
                errs = []
                page.on("pageerror", lambda e: errs.append(str(e)))
                page.on("dialog", lambda d: d.dismiss())
                if a.css != "legacy":
                    page.route("**/*", rewrite)
                if role != "anon":
                    page.goto(base + "/login.html")
                    page.fill("input[name=login]", role)
                    page.fill("input[name=password]", PW)
                    page.click("button.primary")
                    page.wait_for_url(lambda u: "login.html" not in u)
                todo = [("login.html", "")] if role == "anon" else [x for x in pages(db) if x[0] != "login.html"]
                (out / role).mkdir(exist_ok=True)
                for name, q in todo:
                    errs.clear()
                    t0 = time.perf_counter()
                    page.goto(base + "/" + name + q, wait_until="load")
                    try:  # login.html leaves an unread 401 body open, so idle may never fire there
                        page.wait_for_load_state("networkidle", timeout=8000)
                    except Exception:
                        pass
                    ready = time.perf_counter() - t0
                    page.wait_for_timeout(1200)  # chart animations settle
                    nav = page.evaluate("() => { const n = performance.getEntriesByType('navigation')[0]; return n ? [n.domContentLoadedEventEnd, n.loadEventEnd] : [0, 0]; }")
                    page.screenshot(path=str(out / role / (name[:-5] + ".png")), full_page=True, animations="disabled")
                    key = f"{role}/{name}"
                    inv[key] = page.evaluate(INVENTORY_JS)
                    meta["pages"][key] = {"url": page.url.replace(base, ""), "ready_ms": round(ready * 1000), "dcl_ms": round(nav[0]),
                                          "load_ms": round(nav[1]), "errors": list(errs)}
                    print(f"{key:40s} {meta['pages'][key]['ready_ms']:5d}ms {'ERR ' + errs[0][:60] if errs else ''}", flush=True)
                ctx.close()
            b.close()
    finally:
        proc.terminate()
        proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)
    (out / "inventory.json").write_text(json.dumps(inv, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(meta['pages'])} pages -> {out}")


def compare(a):
    from PIL import Image, ImageChops
    w = str(a.width)
    A, B = OUT / a.a / w, OUT / a.b / w
    ia, ib = (json.loads((d / "inventory.json").read_text(encoding="utf-8")) for d in (A, B))
    ma, mb = (json.loads((d / "meta.json").read_text(encoding="utf-8"))["pages"] for d in (A, B))
    report = {"pixels": {}, "missing": {}, "added": {}, "url": {}, "errors": {}}
    for key in sorted(ia):
        role, name = key.split("/")
        pa, pb = A / role / (name[:-5] + ".png"), B / role / (name[:-5] + ".png")
        if not pb.exists():
            report["pixels"][key] = "missing screenshot"
            continue
        x, y = Image.open(pa).convert("RGB"), Image.open(pb).convert("RGB")
        if x.size != y.size:
            report["pixels"][key] = f"size {x.size} -> {y.size}"
        else:
            d = ImageChops.difference(x, y).convert("L").point(lambda v: 255 if v else 0)
            n = sum(d.histogram()[255:])
            if n:
                report["pixels"][key] = n
        for kind in ia[key]:
            ca, cb = Counter(ia[key][kind]), Counter(ib.get(key, {}).get(kind, []))
            if ca - cb:
                report["missing"].setdefault(key, {})[kind] = sorted((ca - cb).elements())
            if cb - ca:
                report["added"].setdefault(key, {})[kind] = sorted((cb - ca).elements())
        if ma[key]["url"] != mb.get(key, {}).get("url"):
            report["url"][key] = [ma[key]["url"], mb.get(key, {}).get("url")]
        if mb.get(key, {}).get("errors"):
            report["errors"][key] = mb[key]["errors"]
    ra, rb = [ma[k]["ready_ms"] for k in ma if k in mb], [mb[k]["ready_ms"] for k in ma if k in mb]
    report["timing"] = {"median_ready_ms": [statistics.median(ra), statistics.median(rb)],
                        "ratio": round(statistics.median(rb) / statistics.median(ra), 3)}
    (B / f"compare_{a.a}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"pages {len(ia)} | pixel diffs {len(report['pixels'])} | missing-info pages {len(report['missing'])} | "
          f"added-info pages {len(report['added'])} | url changes {len(report['url'])} | js errors {len(report['errors'])} | "
          f"median ready {report['timing']['median_ready_ms']} ratio {report['timing']['ratio']}")
    for k, v in list(report["pixels"].items())[:20]:
        print("  diff", k, v)
    for k, v in list(report["missing"].items())[:20]:
        print("  missing", k, json.dumps(v, ensure_ascii=False)[:200])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("shoot")
    s.add_argument("label")
    s.add_argument("--width", type=int, default=1440)
    s.add_argument("--roles", default=",".join(ROLES))
    s.add_argument("--css", choices=["legacy", "entry", "entry+ds"], default="legacy")
    s.add_argument("--db", default="var/hris_synthetic_v2.db")
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--width", type=int, default=1440)
    a = ap.parse_args()
    shoot(a) if a.cmd == "shoot" else compare(a)
