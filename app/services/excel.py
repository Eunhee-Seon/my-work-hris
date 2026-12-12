"""Excel export (multi-sheet, permission filtered, formula-injection safe) and compensation import
(upload -> staging -> validate -> diff -> confirm -> atomic commit -> audit). Blank cell = no change; CLEAR not allowed here.
"""
from __future__ import annotations

import hashlib
import io
import json
import uuid
from datetime import date, datetime

from openpyxl import Workbook, load_workbook

from ..auth import Principal
from ..db import now_utc, transaction
from .audit import audit
from .corehr import HRValidationError, apply_comp_change
from .people import business_date, directory

MAX_BYTES = 2 * 1024 * 1024
TEMPLATE_VERSION = "COMP-IMPORT-v1"
COMP_COLUMNS = ["employee_id", "effective_date", "annual_base", "annual_pbb_target", "currency", "expected_comp_id", "note"]
DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def safe(v):
    """Neutralise spreadsheet formula injection; ids/phones stay text."""
    if isinstance(v, str) and v.startswith(DANGEROUS):
        return "'" + v
    return v


def _sheet(wb, title, header, rows):
    ws = wb.create_sheet(title)
    ws.append(header)
    for r in rows:
        ws.append([safe(r.get(h)) for h in header])
    for c in ws[1]:
        c.font = c.font.copy(bold=True)
    ws.freeze_panes = "A2"
    for col in ws.iter_cols(min_row=2):
        for cell in col:
            if isinstance(cell.value, str):
                cell.number_format = "@"


def export_workbook(conn, user: Principal, as_of: str, status: str, country: str | None, org_id: str | None, sheets: list[str]) -> tuple[bytes, dict]:
    d = directory(conn, user, as_of, status=status, country=country, org_id=org_id, limit=10**6)
    ids = [r["employee_id"] for r in d["rows"]]
    wb = Workbook()
    meta = wb.active
    meta.title = "README"
    info = {"system": "NEXORA HRIS (100% synthetic)", "as_of": as_of, "generated_at": now_utc(), "generated_by": user.login,
            "filters": json.dumps({"status": status, "country": country, "org_id": org_id}), "file_version": "EXPORT-v1",
            "units": "날짜 ISO-8601, 금액 원통화(KRW/USD), 주식=주 수", "note": "민감 필드는 권한 없으면 제외. 사번/전화는 텍스트."}
    for k, v in info.items():
        meta.append([k, v])
    _sheet(wb, "employees", ["employee_id", "display_name", "emp_status", "on_leave", "hire_date", "exit_date", "org_id", "org_name",
                             "group_code", "job_title", "position", "work_country", "office", "nationality"], d["rows"])
    included, skipped = ["employees"], []

    def allowed(section):
        return [i for i in ids if section in user.sections_for(conn, i, as_of)]

    def q(sql, section):
        ok = allowed(section)
        if not ok:
            return None
        ph = ",".join("?" * len(ok))
        return [dict(r) for r in conn.execute(sql.format(ph=ph), ok)]
    specs = {
        "assignments": ("org_history", "SELECT * FROM assignments WHERE employee_id IN ({ph}) ORDER BY employee_id, valid_from"),
        "education": ("education_career", "SELECT * FROM education WHERE employee_id IN ({ph}) ORDER BY employee_id, start_date"),
        "career": ("education_career", "SELECT * FROM career_history WHERE employee_id IN ({ph}) ORDER BY employee_id, start_date"),
        "compensation": ("compensation", "SELECT * FROM compensation_history WHERE employee_id IN ({ph}) ORDER BY employee_id, valid_from"),
        "performance": ("performance", "SELECT review_id, employee_id, year, status, final_grade, finalized_date FROM performance_reviews WHERE employee_id IN ({ph})"),
        "patents": ("research", "SELECT i.employee_id, i.inventor_order, p.* FROM patent_inventors i JOIN patents p USING(patent_id) WHERE i.employee_id IN ({ph})"),
        "training": ("learning", "SELECT * FROM training_history WHERE employee_id IN ({ph})"),
    }
    for s in sheets:
        if s not in specs:
            continue
        section, sql = specs[s]
        rows = q(sql, section)
        if rows is None:
            skipped.append(s)
            continue
        _sheet(wb, s, list(rows[0].keys()) if rows else ["(no rows)"], rows)
        included.append(s)
    meta.append(["sheets_included", ", ".join(included)])
    meta.append(["sheets_skipped_no_permission", ", ".join(skipped)])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), {"rows": len(ids), "included": included, "skipped": skipped}


def comp_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "compensation"
    ws.append(COMP_COLUMNS)
    ws.append(["NX0004", "2027-01-01", "", "", "", "", "빈 칸 = 변경 없음. 효력일 필수. expected_comp_id는 export 기준 보상 ID(동시수정 방지)"])
    g = wb.create_sheet("dictionary")
    for r in [["column", "rule"], ["employee_id", "필수, 기존 사번(신규 사번은 서버 발급 — 이 양식으로 생성 불가)"],
              ["effective_date", "필수, YYYY-MM-DD, 현재 보상 시작일 이후"], ["annual_base", "정수 ≥0, 빈 칸=변경 없음. 주 12시간 고정 OT 포함 금액"],
              ["annual_pbb_target", "정수 ≥0, 목표 PBB(실지급 아님)"], ["currency", "빈 칸 또는 현재 통화와 동일"],
              ["expected_comp_id", "선택. 다르면 버전 충돌로 거절"], ["template_version", TEMPLATE_VERSION]]:
        g.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def stage_comp_import(conn, user: Principal, filename: str, data: bytes) -> dict:
    if not user.can("excel.import"):
        raise PermissionError("excel.import")
    if len(data) > MAX_BYTES:
        raise HRValidationError("파일 크기 2MB 초과")
    if not filename.lower().endswith(".xlsx") or not data.startswith(b"PK"):
        raise HRValidationError(".xlsx 파일만 허용")
    digest = hashlib.sha256(data).hexdigest()
    if conn.execute("SELECT 1 FROM import_batches WHERE module='compensation' AND file_hash=? AND status='COMMITTED'", (digest,)).fetchone():
        raise HRValidationError("이미 반영된 동일 파일(재업로드 중복 방지)")
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=False)   # formulas come back as "=..." and are rejected
        ws = wb["compensation"] if "compensation" in wb.sheetnames else wb.worksheets[0]
        rows = list(ws.iter_rows(values_only=True))
    except Exception as e:  # malformed archive etc.
        raise HRValidationError(f"엑셀 파싱 실패: {type(e).__name__}") from e
    if not rows or [(_cell(c)) for c in rows[0][:len(COMP_COLUMNS)]] != COMP_COLUMNS:
        raise HRValidationError(f"헤더가 템플릿과 다름: {COMP_COLUMNS}")
    batch = "IMP-" + uuid.uuid4().hex[:10]
    staged, seen = [], set()
    for n, raw in enumerate(rows[1:], start=2):
        vals = {k: _cell(raw[i] if i < len(raw) else None) for i, k in enumerate(COMP_COLUMNS)}
        if not any(vals[k] for k in COMP_COLUMNS[:6]):
            continue
        errs = []
        eid, d = vals["employee_id"], vals["effective_date"]
        if any(v.startswith("=") for v in vals.values()):
            errs.append("수식 셀은 허용되지 않음(값만 입력)")
        if any(v.upper() == "CLEAR" for v in vals.values()):
            errs.append("CLEAR는 보상 필드에 허용되지 않음")
        try:
            date.fromisoformat(d)
        except ValueError:
            errs.append("effective_date 형식 오류")
        for k in ("annual_base", "annual_pbb_target"):
            if vals[k] and (not vals[k].lstrip("-").isdigit() or int(vals[k]) < 0):
                errs.append(f"{k}는 0 이상 정수")
        if (eid, d) in seen or eid in {s[0] for s in seen}:
            errs.append("파일 내 같은 사번 중복")
        seen.add((eid, d))
        cur = None
        if not errs:
            if not conn.execute("SELECT 1 FROM employees WHERE employee_id=?", (eid,)).fetchone():
                errs.append("존재하지 않는 사번")
            elif "compensation" not in user.sections_for(conn, eid, d):
                errs.append("해당 직원 보상 권한 없음")
            else:
                cur = conn.execute("SELECT * FROM compensation_history WHERE employee_id=? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)", (eid, d, d)).fetchone()
                if not cur:
                    errs.append("효력일에 유효한 보상/재직 없음")
                elif vals["expected_comp_id"] and vals["expected_comp_id"] != cur["comp_id"]:
                    errs.append(f"버전 충돌: 파일 기준 {vals['expected_comp_id']} ≠ 현재 {cur['comp_id']}")
                elif cur["valid_from"] >= d:
                    errs.append("현재 보상 시작일 이후 효력일만 가능")
                elif vals["currency"] and vals["currency"] != cur["currency"]:
                    errs.append("통화 변경 불가")
        action, preview = "ERROR", {}
        if not errs and cur:
            nb = int(vals["annual_base"]) if vals["annual_base"] else cur["annual_base"]
            npb = int(vals["annual_pbb_target"]) if vals["annual_pbb_target"] else cur["annual_pbb_target"]
            preview = {"before": {"comp_id": cur["comp_id"], "annual_base": cur["annual_base"], "annual_pbb_target": cur["annual_pbb_target"], "currency": cur["currency"]},
                       "after": {"annual_base": nb, "annual_pbb_target": npb, "effective_date": d}}
            action = "SAME" if (nb, npb) == (cur["annual_base"], cur["annual_pbb_target"]) else "NEW"
            vals["expected_comp_id"] = vals["expected_comp_id"] or cur["comp_id"]   # pin the version seen at preview
        staged.append((batch, n, eid, action, json.dumps({**vals, "preview": preview}, ensure_ascii=False), json.dumps(errs, ensure_ascii=False)))
    nerr = sum(1 for s in staged if s[3] == "ERROR")
    with transaction(conn):
        conn.execute("""INSERT INTO import_batches(batch_id,module,file_name,file_hash,template_version,status,actor_user_id,row_count,error_count,created_at,correlation_id)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (batch, "compensation", filename[:120], digest, TEMPLATE_VERSION,
                                                           "FAILED" if nerr or not staged else "VALIDATED", user.user_id, len(staged), nerr, now_utc(), batch))
        conn.executemany("INSERT INTO import_rows VALUES (?,?,?,?,?,?)", staged)
        audit(conn, user.user_id, "IMPORT_STAGE", "import_batches", batch, None, {"rows": len(staged), "errors": nerr, "hash": digest}, correlation_id=batch)
    return batch_preview(conn, batch)


def batch_preview(conn, batch_id: str) -> dict:
    b = conn.execute("SELECT * FROM import_batches WHERE batch_id=?", (batch_id,)).fetchone()
    if not b:
        raise HRValidationError("배치 없음")
    rows = [{"row_no": r["row_no"], "employee_id": r["entity_key"], "action": r["action"], **json.loads(r["payload_json"]),
             "errors": json.loads(r["validation_json"] or "[]")} for r in conn.execute("SELECT * FROM import_rows WHERE batch_id=? ORDER BY row_no", (batch_id,))]
    counts = {}
    for r in rows:
        counts[r["action"]] = counts.get(r["action"], 0) + 1
    return {**dict(b), "counts": counts, "rows": rows}


def commit_comp_import(conn, user: Principal, batch_id: str) -> dict:
    if not user.can("excel.import"):
        raise PermissionError("excel.import")
    b = conn.execute("SELECT * FROM import_batches WHERE batch_id=?", (batch_id,)).fetchone()
    if not b or b["status"] != "VALIDATED":
        raise HRValidationError("검증 통과(VALIDATED) 배치만 반영 가능 — 오류 행이 하나라도 있으면 전체 중단")
    rows = conn.execute("SELECT * FROM import_rows WHERE batch_id=? AND action='NEW' ORDER BY row_no", (batch_id,)).fetchall()
    try:
        with transaction(conn):
            applied = []
            for r in rows:
                p = json.loads(r["payload_json"])
                applied.append(apply_comp_change(conn, p, user.user_id, batch_id))   # re-validates + version pin
            conn.execute("UPDATE import_batches SET status='COMMITTED', committed_at=? WHERE batch_id=?", (now_utc(), batch_id))
            audit(conn, user.user_id, "IMPORT_COMMIT", "import_batches", batch_id, None, {"applied": len(applied)}, correlation_id=batch_id)
    except Exception as e:
        with transaction(conn):
            conn.execute("UPDATE import_batches SET status='FAILED', error_count=error_count+1 WHERE batch_id=?", (batch_id,))
            audit(conn, user.user_id, "IMPORT_FAILED", "import_batches", batch_id, None, {"error": str(e)}, correlation_id=batch_id)
        raise HRValidationError(f"반영 실패, 전체 롤백: {e}") from e
    return {"batch_id": batch_id, "status": "COMMITTED", "applied": len(applied)}
