"""Review calibration (평가 캘리브레이션) and its pay preview.

Flow: self-assessment grade (본인 평가, entered from the self-review form) -> IN_REVIEW (evaluator enters a proposed grade) -> CALIBRATION (calibrated grade, compared by division) -> FINAL
(final_grade = calibrated grade, or the proposed grade when calibration kept it). Grades are entered by people; nothing
here computes a grade from scores. Every entry can be corrected, and every entry and correction is appended to
review_grade_steps (append-only log), so the path 본인 -> 조직장 -> 캘리브레이션 1차, 2차 ... -> 확정 and each correction stay
visible. A change inside a round corrects that round; the next round starts only when someone starts it (next_round). The reference distribution is HR input shown for comparison only.

The pay preview multiplies each person's current base by a raise % per grade that the user types in. It writes nothing,
and there is no default guide: the system never proposes a grade -> raise rule.
"""
from __future__ import annotations

import json
import uuid

from ..db import now_utc, transaction
from . import perfcomp as PC
from .audit import audit, row
from .corehr import HRValidationError
from .people import org_versions

EDITABLE = ("DRAFT", "IN_REVIEW", "CALIBRATION")


_manages_perf = PC.manages_perf


def _division(vers, org):
    """Top unit under the CEO (CTO / CFO / 영업 / 전략 / 마케팅 …): the level calibration is usually run at."""
    seen, path = set(), []
    while org and org not in seen and org in vers:
        seen.add(org)
        path.append(org)
        org = vers[org].get("parent_org_id")
    if not path:
        return "미확인"
    top = path[-2] if len(path) >= 2 else path[-1]
    return vers[top]["org_name"]


def _rows(conn, user, year):
    d = PC._today(conn)
    vers = org_versions(conn, min(f"{year}-12-31", d))
    prev = {r["employee_id"]: r["final_grade"] for r in conn.execute("SELECT employee_id, final_grade FROM performance_reviews WHERE year=? AND status='FINAL'", (year - 1,))}
    out = []
    for r in conn.execute("""SELECT r.review_id, r.employee_id, r.status, r.performance_score, r.competency_score, r.final_grade, e.display_name,
                             c.self_grade, c.proposed_grade, c.calibrated_grade, c.note FROM performance_reviews r JOIN employees e USING(employee_id)
                             LEFT JOIN review_calibrations c USING(review_id) WHERE r.year=? ORDER BY r.employee_id""", (year,)):
        if not _manages_perf(conn, user, r["employee_id"], d):
            continue
        x = dict(r)
        a = PC._assignment_at(conn, x["employee_id"], min(f"{year}-12-31", d))
        x["org_name"] = a and a["org_name"]
        x["division"] = _division(vers, a and a["org_id"])
        x["prev_grade"] = prev.get(x["employee_id"])
        x["grade"] = x["final_grade"] or x["calibrated_grade"] or x["proposed_grade"]     # the grade in force at this step
        x["cal_round"] = _round_no(conn, x["review_id"])
        out.append(x)
    return out


def board(conn, user, year: int) -> dict:
    if not user.can("performance.view"):
        raise PermissionError("performance.view")
    rows = _rows(conn, user, year)
    gs = PC.grades(conn)
    by = {}
    for x in rows:
        for key in (x["division"], "전체"):
            b = by.setdefault(key, {"division": key, "n": 0, "graded": 0, "proposed": dict.fromkeys(gs, 0), "current": dict.fromkeys(gs, 0)})
            b["n"] += 1
            if x["proposed_grade"]:
                b["proposed"][x["proposed_grade"]] += 1
            if x["grade"]:
                b["current"][x["grade"]] += 1
                b["graded"] += 1
    g = conn.execute("SELECT guide_json, updated_at FROM review_calibration_guides WHERE year=?", (year,)).fetchone()
    return {"year": year, "grades": gs, "rows": rows, "summary": sorted(by.values(), key=lambda b: (b["division"] == "전체", b["division"])),
            "guide": json.loads(g["guide_json"]) if g else None, "guide_updated_at": g and g["updated_at"],
            "can_manage": user.can("performance.manage"), "can_pay": user.can("analytics.comp") or user.can("comp.request"),
            "years": [r[0] for r in conn.execute("SELECT DISTINCT year FROM performance_reviews ORDER BY year DESC")],
            "note": "등급은 평가자·캘리브레이션 회의에서 사람이 정합니다. 점수로 등급을 계산하지 않습니다. 참고 분포는 비교용이며 강제하지 않습니다."}


def _review_for_edit(conn, user, rid):
    if not user.can("performance.manage"):
        raise PermissionError("performance.manage")
    rv = row(conn, "performance_reviews", "review_id", rid)
    if not rv:
        raise LookupError(rid)
    if not _manages_perf(conn, user, rv["employee_id"], PC._today(conn)):
        raise PermissionError("performance")
    return rv


def save(conn, user, items: list[dict]) -> dict:
    gs = set(PC.grades(conn))
    cid = uuid.uuid4().hex
    changed = 0
    with transaction(conn):
        for it in items:
            rv = _review_for_edit(conn, user, it.get("review_id"))
            if rv["status"] not in EDITABLE:
                raise HRValidationError(f"{rv['employee_id']}: 확정된 평가는 캘리브레이션 대상이 아님 (정정 절차 사용)")
            cur = row(conn, "review_calibrations", "review_id", rv["review_id"]) or {"self_grade": None, "proposed_grade": None, "calibrated_grade": None, "note": None}
            new = {k: (it[k] or None) if k in it else cur[k] for k in ("self_grade", "proposed_grade", "calibrated_grade", "note")}
            for k in ("self_grade", "proposed_grade", "calibrated_grade"):
                if new[k] is not None and new[k] not in gs:
                    raise HRValidationError(f"{rv['employee_id']}: 등급은 {'/'.join(PC.grades(conn))} 중 하나")
            if new["calibrated_grade"] != cur["calibrated_grade"] and rv["status"] != "CALIBRATION":
                raise HRValidationError(f"{rv['employee_id']}: 조정 등급은 캘리브레이션 단계에서만 입력")
            if new["self_grade"] != cur["self_grade"] and rv["status"] not in ("DRAFT", "IN_REVIEW"):
                raise HRValidationError(f"{rv['employee_id']}: 본인 평가 등급은 검토 단계까지만 입력")
            if new == {k: cur[k] for k in new}:
                continue
            ts = now_utc()
            conn.execute("""INSERT INTO review_calibrations(review_id, self_grade, proposed_grade, calibrated_grade, note, updated_by, updated_at) VALUES (?,?,?,?,?,?,?)
                            ON CONFLICT(review_id) DO UPDATE SET self_grade=excluded.self_grade, proposed_grade=excluded.proposed_grade,
                            calibrated_grade=excluded.calibrated_grade, note=excluded.note, updated_by=excluded.updated_by, updated_at=excluded.updated_at""",
                         (rv["review_id"], new["self_grade"], new["proposed_grade"], new["calibrated_grade"], new["note"], user.user_id, ts))
            for k, stage in (("self_grade", "SELF"), ("proposed_grade", "LEADER"), ("calibrated_grade", "CALIBRATION")):
                if new[k] != cur[k]:
                    _step(conn, rv["review_id"], stage, new[k], new["note"] if stage == "CALIBRATION" else None, user.user_id, ts)
            audit(conn, user.user_id, "REVIEW_CALIBRATE", "review_calibrations", rv["review_id"], {k: cur[k] for k in new}, new, correlation_id=cid)
            changed += 1
    return {"changed": changed}


def _round_no(conn, rid) -> int:
    return conn.execute("SELECT COALESCE(MAX(round_no), 0) FROM review_grade_steps WHERE review_id=? AND stage='CALIBRATION'", (rid,)).fetchone()[0]


def _step(conn, rid, stage, grade, note, by, ts, new_round=False):
    """Append one log entry. Calibration entries go to the current round (a correction if that round has one), or open the next."""
    n = 1
    if stage == "CALIBRATION":
        n = max(1, _round_no(conn, rid) + (1 if new_round else 0))
    conn.execute("INSERT INTO review_grade_steps(review_id, stage, round_no, grade, note, entered_by, entered_at) VALUES (?,?,?,?,?,?,?)",
                 (rid, stage, n, grade, note, by, ts))


def next_round(conn, user, review_ids: list[str], note: str | None = None) -> dict:
    """Start 2차, 3차 ... calibration: the new round opens with the current calibrated grade carried over (then corrected as needed)."""
    if not review_ids:
        raise HRValidationError("대상 없음")
    ts, cid = now_utc(), uuid.uuid4().hex
    with transaction(conn):
        for rid in review_ids:
            rv = _review_for_edit(conn, user, rid)
            c = row(conn, "review_calibrations", "review_id", rid) or {}
            if rv["status"] != "CALIBRATION" or not c.get("calibrated_grade"):
                raise HRValidationError(f"{rv['employee_id']}: 캘리브레이션 단계에서 등급이 입력된 건만 다음 차수로 넘길 수 있음")
            if not _round_no(conn, rid):   # grade entered before the log existed: record it as round 1 first
                _step(conn, rid, "CALIBRATION", c["calibrated_grade"], c.get("note"), user.user_id, ts)
            _step(conn, rid, "CALIBRATION", c["calibrated_grade"], note or "다음 차수 시작 (직전 등급 유지)", user.user_id, ts, new_round=True)
            audit(conn, user.user_id, "REVIEW_CALIBRATION_ROUND", "review_grade_steps", rid, None, {"round_no": _round_no(conn, rid), "note": note}, correlation_id=cid)
    return {"rounds": len(review_ids)}


def move(conn, user, review_ids: list[str], to: str) -> dict:
    """Bulk step: IN_REVIEW -> CALIBRATION, or CALIBRATION -> FINAL (final grade = calibrated, else proposed)."""
    frm = {"CALIBRATION": "IN_REVIEW", "FINAL": "CALIBRATION"}.get(to)
    if not frm:
        raise HRValidationError("허용 전환: 검토 중 → 캘리브레이션, 캘리브레이션 → 확정")
    if not review_ids:
        raise HRValidationError("대상 없음")
    cid = uuid.uuid4().hex
    d = PC._today(conn)
    with transaction(conn):
        for rid in review_ids:
            rv = _review_for_edit(conn, user, rid)
            if rv["status"] != frm:
                raise HRValidationError(f"{rv['employee_id']}: 현재 상태 {rv['status']} — {frm} 상태만 전환")
            if to == "FINAL":
                c = row(conn, "review_calibrations", "review_id", rid) or {}
                g = c.get("calibrated_grade") or c.get("proposed_grade")
                if not g:
                    raise HRValidationError(f"{rv['employee_id']}: 제안·조정 등급이 없어 확정할 수 없음")
                PC.finalize_snapshot(conn, user, rid)
                _step(conn, rid, "FINAL", g, None, user.user_id, now_utc())
                conn.execute("UPDATE performance_reviews SET status='FINAL', final_grade=?, finalized_date=? WHERE review_id=?", (g, d, rid))
            else:
                conn.execute("UPDATE performance_reviews SET status='CALIBRATION' WHERE review_id=?", (rid,))
            audit(conn, user.user_id, "REVIEW_" + to, "performance_reviews", rid, rv, row(conn, "performance_reviews", "review_id", rid), correlation_id=cid)
    return {"moved": len(review_ids), "to": to}


def save_guide(conn, user, year: int, guide: dict | None) -> dict:
    if not user.can("performance.manage"):
        raise PermissionError("performance.manage")
    gs = PC.grades(conn)
    with transaction(conn):
        before = conn.execute("SELECT guide_json FROM review_calibration_guides WHERE year=?", (year,)).fetchone()
        if not guide:
            conn.execute("DELETE FROM review_calibration_guides WHERE year=?", (year,))
        else:
            clean = {}
            for g, v in guide.items():
                if g not in gs:
                    raise HRValidationError(f"알 수 없는 등급 {g}")
                if v in (None, ""):
                    continue
                v = float(v)
                if not 0 <= v <= 100:
                    raise HRValidationError("비율은 0–100%")
                clean[g] = v
            if clean and abs(sum(clean.values()) - 100) > 0.5:
                raise HRValidationError(f"참고 분포 합계가 100%가 아님 ({sum(clean.values()):g}%)")
            conn.execute("""INSERT INTO review_calibration_guides VALUES (?,?,?,?) ON CONFLICT(year) DO UPDATE SET guide_json=excluded.guide_json,
                            updated_by=excluded.updated_by, updated_at=excluded.updated_at""", (year, json.dumps(clean), user.user_id, now_utc()))
        audit(conn, user.user_id, "CALIBRATION_GUIDE", "review_calibration_guides", str(year), before and json.loads(before[0]), guide, correlation_id=uuid.uuid4().hex)
    return board(conn, user, year)


def pay_preview(conn, user, year: int, guide: dict) -> dict:
    """Base increase if each grade got the raise % the user typed in. Uses current base (run-rate), per currency; writes nothing."""
    if not (user.can("analytics.comp") or user.can("comp.request")):
        raise PermissionError("analytics.comp")
    gs = PC.grades(conn)
    pct = {}
    for g, v in (guide or {}).items():
        if g in gs and v not in (None, ""):
            v = float(v)
            if not -20 <= v <= 50:
                raise HRValidationError("인상률은 -20 ~ 50%")
            pct[g] = v
    if not pct:
        raise HRValidationError("등급별 인상률을 하나 이상 입력")
    d = PC._today(conn)
    rows = [x for x in _rows(conn, user, year) if "compensation" in user.sections_for(conn, x["employee_id"], d)]
    cells, missing = {}, {"no_grade": 0, "no_pct": 0, "no_comp": 0}
    for x in rows:
        if not x["grade"]:
            missing["no_grade"] += 1
            continue
        if x["grade"] not in pct:
            missing["no_pct"] += 1
            continue
        c = PC._comp_at(conn, x["employee_id"], d)
        if not c or not conn.execute("SELECT 1 FROM employment_spells WHERE employee_id=? AND hire_date<=? AND (exit_date IS NULL OR ?<exit_date)", (x["employee_id"], d, d)).fetchone():
            missing["no_comp"] += 1
            continue
        inc = round(c["annual_base"] * pct[x["grade"]] / 100)
        for key in ((x["division"], x["grade"], c["currency"]), ("전체", x["grade"], c["currency"]), (x["division"], "합계", c["currency"]), ("전체", "합계", c["currency"])):
            b = cells.setdefault(key, {"division": key[0], "grade": key[1], "currency": key[2], "n": 0, "base": 0, "increase": 0})
            b["n"] += 1
            b["base"] += c["annual_base"]
            b["increase"] += inc
    order = gs + ["합계"]
    out = sorted(cells.values(), key=lambda b: (b["division"] == "전체", b["division"], b["currency"], order.index(b["grade"])))
    for b in out:
        b["increase_pct"] = round(b["increase"] / b["base"] * 100, 2) if b["base"] else None
    return {"year": year, "guide_used": pct, "as_of": d, "rows": out, "excluded": missing, "n": len(rows),
            "basis": "현재 기본연봉(run-rate) × 입력한 등급별 인상률. 원통화별 합계(환율 환산 없음). 실제 반영은 보상 관리 → 연봉조정 라운드에서 결재 후 이루어집니다.",
            "assumption": "등급별 인상률은 화면에서 입력한 가정값입니다. 회사 정책이 아닙니다."}
