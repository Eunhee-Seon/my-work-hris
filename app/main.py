"""FastAPI app. Run: .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8000  ->  http://127.0.0.1:8000/"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db as dbm
from . import readonly as RO
from .api import router
from .services import metrics as M

app = FastAPI(title="NEXORA HRIS (synthetic)", version="1.0.0")
app.include_router(router)


@app.middleware("http")
async def security_headers(request, call_next):
    if RO.READONLY and request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path not in RO.ALLOWED_WRITES:
        return JSONResponse({"detail": RO.MESSAGE}, status_code=403)          # read-only showcase: nothing can be changed
    resp = await call_next(request)
    if RO.READONLY:
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    # Employee 360 modal frames employee.html from the same origin; any other site still cannot frame the app (clickjacking).
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    resp.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    else:
        resp.headers.setdefault("Cache-Control", "no-cache")    # static pages/JS/CSS: revalidate (ETag) so UI updates show without a hard refresh
    return resp


@app.get("/api/health")
def health():
    conn = dbm.connect()
    try:
        seeded = conn.execute("SELECT COUNT(*) FROM seed_files").fetchone()[0]
        q = conn.execute("SELECT run_id, as_of_date, ruleset_version, ran_at, fail_count, warn_count FROM quality_runs ORDER BY ran_at DESC LIMIT 1").fetchone()
        return {"status": "ok", "synthetic": M.setting(conn, "data_status") == "SYNTHETIC",
                "schema_version": dbm.schema_version(conn), "seed_files": seeded, "cutoff": M.setting(conn, "cutoff"),
                "latest_quality_run": dict(q) if q else None}
    finally:
        conn.close()


# public demo (aggregates only) and the local app UI. Uploaded files / DB / PDFs never live under these folders.
if not RO.READONLY:
    try:
        (dbm.ROOT / "public").mkdir(exist_ok=True)
    except OSError:                                      # read-only filesystem: the aggregate page is simply not served
        pass
if (dbm.ROOT / "public").is_dir():                       # not shipped in the read-only deployment
    app.mount("/public", StaticFiles(directory=dbm.ROOT / "public", html=True), name="public")
app.mount("/", StaticFiles(directory=dbm.ROOT / "web", html=True), name="web")
