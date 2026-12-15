"""Exit history, exit interviews and attrition analysis.

- Exit facts reuse what is already stored (spells, assignments, comp, reviews, grants, recruiting) -- nothing is re-entered at exit.
- Interview text is the most restricted section (HR_ADMIN); HR_OPS sees status + primary category only. Reads/writes audited.
- Official reason (spell.exit_reason) / employee-stated reason / HR interpretation are separate fields. Unknown stays unknown.
- Stock/comp settlement is only flagged for review, never auto-decided.
"""
from __future__ import annotations

import json
import statistics
import uuid
from datetime import date

from ..auth import Principal
from ..db import now_utc, transaction
from .audit import audit, row
from .corehr import HRValidationError, _months

TEXT_FIELDS = ["stated_reason", "detail_notes", "improvement_feedback", "hr_review_note", "retention_offer", "regrettable_basis", "rehire_basis"]
FIELDS = ["status", "interview_date", "interviewer_id", "primary_reason", "secondary_reasons", "retention_attempted", "retention_result",
          "regrettable", "rehire_eligible"] + TEXT_FIELDS
SUMMARY_FIELDS = ["status", "interview_date", "primary_reason"]


def categories(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT code, name_ko, parent_code, active FROM exit_reason_categories ORDER BY COALESCE(parent_code, code), parent_code IS NOT NULL, sort_order, name_ko")]


def add_category(conn, user: Principal, parent_code: str, name: str) -> dict:
    if not user.can("settings.edit"):
        raise PermissionError("settings.edit")
    name = (name or "").strip()
    if not name:
        raise HRValidationError("세부 사유명 필수")
    if not conn.execute("SELECT 1 FROM exit_reason_categories WHERE code=? AND parent_code IS NULL", (parent_code,)).fetchone():
        raise HRValidationError("상위 분류는 11개 기본 분류 중 하나")
    if conn.execute("SELECT 1 FROM exit_reason_categories WHERE parent_code=? AND name_ko=?", (parent_code, name)).fetchone():
        raise HRValidationError("이미 있는 세부 사유")
    code = f"{parent_code}.{uuid.uuid4().hex[:6].upper()}"
    with transaction(conn):
        conn.execute("INSERT INTO exit_reason_categories(code,name_ko,parent_code,sort_order,created_by,created_at) VALUES (?,?,?,?,?,?)",
                     (code, name, parent_code, 100, user.user_id, now_utc()))
        audit(conn, user.user_id, "EXIT_REASON_ADD", "exit_reason_categories", code, None, {"name": name, "parent": parent_code}, correlation_id=code)
    return row(conn, "exit_reason_categories", "code", code)


def _primary_assignment(conn, eid, first: bool, before: str | None = None):
    sql = "SELECT a.org_id, a.job_title, a.valid_from FROM assignments a WHERE employee_id=? AND assignment_type='PRIMARY'"
    p = [eid]
    if before:
        sql += " AND valid_from < ?"
        p.append(before)
    return conn.execute(sql + f" ORDER BY valid_from {'ASC' if first else 'DESC'} LIMIT 1", p).fetchone()


def _org_name(conn, org_id, d):
    r = conn.execute("SELECT org_name FROM organization_versions WHERE org_id=? AND valid_from<=? ORDER BY valid_from DESC LIMIT 1", (org_id, d)).fetchone()
    return r[0] if r else org_id


def exit_view(conn, user: Principal, eid: str, sections: set) -> list[dict]:
    """One block per ended (or scheduled) spell, built from stored data only."""
    from .comp import vesting
    out = []
    for sp in conn.execute("SELECT * FROM employment_spells WHERE employee_id=? AND exit_date IS NOT NULL ORDER BY hire_date", (eid,)).fetchall():
        sp = dict(sp)
        x = {k: sp[k] for k in ("spell_id", "hire_date", "exit_date", "exit_type", "exit_reason", "notice_date", "last_working_day")}
        x["last_working_day"] = x["last_working_day"] or None
        x["tenure_months"] = _months(sp["hire_date"], sp["exit_date"])
        x["tenure_days"] = (date.fromisoformat(sp["exit_date"]) - date.fromisoformat(sp["hire_date"])).days
        a0, a1 = _primary_assignment(conn, eid, True), _primary_assignment(conn, eid, False, sp["exit_date"])
        x["org_at_hire"] = a0 and {"org_id": a0["org_id"], "org_name": _org_name(conn, a0["org_id"], sp["hire_date"]), "job_title": a0["job_title"]}
        x["org_at_exit"] = a1 and {"org_id": a1["org_id"], "org_name": _org_name(conn, a1["org_id"], sp["exit_date"]), "job_title": a1["job_title"]}
        x["transfers"] = conn.execute("SELECT COUNT(*) FROM transfer_events WHERE employee_id=? AND effective_date < ?", (eid, sp["exit_date"])).fetchone()[0]
        if "compensation" in sections:
            c0 = conn.execute("SELECT currency, annual_base, annual_pbb_target, valid_from FROM compensation_history WHERE employee_id=? ORDER BY valid_from LIMIT 1", (eid,)).fetchone()
            c1 = conn.execute("SELECT currency, annual_base, annual_pbb_target, valid_from FROM compensation_history WHERE employee_id=? AND valid_from < ? ORDER BY valid_from DESC LIMIT 1",
                              (eid, sp["exit_date"])).fetchone()
            x["comp_at_hire"], x["comp_at_exit"] = c0 and dict(c0), c1 and dict(c1)
        if "recruiting_ref" in sections or "exit_summary" in sections:
            r = conn.execute("""SELECT r.requisition_id, c.channel FROM requisitions r LEFT JOIN candidates c ON c.candidate_id=r.accepted_candidate_id
                                WHERE r.filled_employee_id=?""", (eid,)).fetchone()
            from .recruiting import hire_cost
            hc = hire_cost(conn, eid) if (user.can("recruiting") or user.can("recruiting.edit") or user.role_names & {"HR_ADMIN", "HR_LEAD"}) else None
            x["hiring"] = {"requisition_id": r and r["requisition_id"], "channel": r and r["channel"], "cost": hc,
                           "cost_note": None if hc and hc.get("cost_id") else "직접 채용 비용 기록 없음"}
        if "performance" in sections or "exit_summary" in sections:
            x["reviews"] = [dict(r) for r in conn.execute("SELECT year, status, final_grade FROM performance_reviews WHERE employee_id=? ORDER BY year", (eid,))] \
                if "performance" in sections else None
        if "stock" in sections or "exit_summary" in sections:
            grants = []
            for g in conn.execute("SELECT grant_id, grant_date, shares_granted, grant_status FROM stock_grants WHERE employee_id=?", (eid,)).fetchall():
                v = vesting(conn, g["grant_id"], sp["exit_date"])
                grants.append({**dict(g), "vested_at_exit": v.get("vested_shares"), "unvested_at_exit": g["shares_granted"] - (v.get("vested_shares") or 0),
                               "exercised": v.get("exercised_shares")})
            x["stock"] = grants
            x["settlement_review"] = True
            x["settlement_note"] = "스톡옵션·보상 정산은 보상 정책·계약에 따라 검토 대상(자동 확정하지 않음)"
        if "exit_interview" in sections or "exit_summary" in sections:
            iv = conn.execute("SELECT * FROM exit_interviews WHERE spell_id=?", (sp["spell_id"],)).fetchone()
            if iv is None:
                x["interview"] = None
            else:
                iv = dict(iv)
                iv["secondary_reasons"] = json.loads(iv["secondary_reasons"])
                x["interview"] = iv if "exit_interview" in sections else {k: iv[k] for k in SUMMARY_FIELDS}
            x["interview_access"] = "FULL" if "exit_interview" in sections else "SUMMARY"
        out.append(x)
    return out


def save_interview(conn, user: Principal, eid: str, spell_id: str, body: dict) -> dict:
    from .people import business_date
    if "exit_interview" not in user.sections_for(conn, eid, business_date(conn)):
        raise PermissionError("exit_interview")
    sp = row(conn, "employment_spells", "spell_id", spell_id)
    if not sp or sp["employee_id"] != eid or not sp["exit_date"]:
        raise HRValidationError("퇴사 처리된 고용 구간이 아님")
    v = {k: body.get(k) for k in FIELDS if k in body}
    for k, val in list(v.items()):
        if isinstance(val, str):
            v[k] = val.strip() or None
    if v.get("status") not in ("PLANNED", "CONDUCTED", "NOT_CONDUCTED", "DECLINED"):
        raise HRValidationError("면담 상태는 예정/실시/미실시/거부")
    if v["status"] != "CONDUCTED":
        for k in ("stated_reason", "detail_notes"):
            if v.get(k):
                raise HRValidationError("면담을 실시하지 않은 경우 직원 진술·상세 내용은 기록하지 않음")
            v[k] = None
    elif not v.get("interview_date"):
        raise HRValidationError("면담 실시 시 면담일 필수")
    cats = {r[0] for r in conn.execute("SELECT code FROM exit_reason_categories WHERE active=1")}
    if v.get("primary_reason") and v["primary_reason"] not in cats:
        raise HRValidationError("주요 사유는 분류 목록에서 선택")
    sec = v.get("secondary_reasons") or []
    if isinstance(sec, str):
        sec = [s for s in sec.split(",") if s]
    if any(s not in cats for s in sec):
        raise HRValidationError("보조 사유는 분류 목록에서 선택")
    if v.get("primary_reason") and v["primary_reason"] in sec:
        raise HRValidationError("보조 사유에 주요 사유를 중복 선택할 수 없음")
    v["secondary_reasons"] = json.dumps(sorted(set(sec)), ensure_ascii=False)
    for k in ("retention_attempted", "regrettable"):
        if v.get(k) in ("", None):
            v[k] = None
        elif str(v[k]) in ("1", "true", "True", "예"):
            v[k] = 1
        elif str(v[k]) in ("0", "false", "False", "아니오"):
            v[k] = 0
        else:
            raise HRValidationError(f"{k}: 예/아니오/미정")
    if v.get("retention_attempted") != 1 and v.get("retention_result") not in (None, "NA"):
        raise HRValidationError("리텐션 결과는 리텐션 시도 시에만 입력")
    if v.get("interviewer_id") and not conn.execute("SELECT 1 FROM employees WHERE employee_id=?", (v["interviewer_id"],)).fetchone():
        raise HRValidationError("면담 담당자는 임직원 중에서 선택")
    with transaction(conn):
        before = row(conn, "exit_interviews", "spell_id", spell_id)
        cols = {**{k: None for k in FIELDS}, **v, "updated_by": user.user_id, "updated_at": now_utc()}
        if before:
            conn.execute(f"UPDATE exit_interviews SET {', '.join(k + '=?' for k in cols)}, row_version=row_version+1 WHERE spell_id=?", (*cols.values(), spell_id))
        else:
            conn.execute(f"INSERT INTO exit_interviews(spell_id, employee_id, {', '.join(cols)}) VALUES (?,?,{','.join('?' * len(cols))})", (spell_id, eid, *cols.values()))
        audit(conn, user.user_id, "EXIT_INTERVIEW_SAVE", "exit_interviews", spell_id, before, row(conn, "exit_interviews", "spell_id", spell_id),
              correlation_id=uuid.uuid4().hex)
    return row(conn, "exit_interviews", "spell_id", spell_id)


# ------------------------------------------------------------------ attrition analysis (live DB, aggregates only)
def _hc(conn, d):
    return conn.execute("SELECT COUNT(DISTINCT employee_id) FROM employment_spells WHERE hire_date<=:d AND (exit_date IS NULL OR :d<exit_date)", {"d": d}).fetchone()[0]


def _avg_hc(conn, start, end):
    return (_hc(conn, start) + _hc(conn, end)) / 2


def _rate(n, avg):
    return round(100 * n / avg, 1) if avg else None


def attrition(conn, as_of: str, k: int = 5, early_months: int = 12) -> dict:
    exits = [dict(r) for r in conn.execute("""SELECT s.spell_id, s.employee_id, s.hire_date, s.exit_date, s.exit_type, s.exit_reason,
        (SELECT o.group_code FROM assignments a JOIN organizations o USING(org_id) WHERE a.employee_id=s.employee_id AND a.assignment_type='PRIMARY'
           AND a.valid_from < s.exit_date ORDER BY a.valid_from DESC LIMIT 1) grp
        FROM employment_spells s WHERE s.exit_date IS NOT NULL AND s.exit_date <= ? ORDER BY s.exit_date""", (as_of,))]
    for e in exits:
        e["tenure_months"] = _months(e["hire_date"], e["exit_date"])
        e["early"] = e["tenure_months"] < early_months
    in_window = {e["spell_id"] for e in exits}
    iv = {r["spell_id"]: dict(r) for r in conn.execute("SELECT * FROM exit_interviews") if r["spell_id"] in in_window}
    years = sorted({e["exit_date"][:4] for e in exits} | {as_of[:4]})
    by_year = []
    for y in years:
        start, end = f"{y}-01-01", min(f"{y}-12-31", as_of)
        ys = [e for e in exits if e["exit_date"][:4] == y]
        avg = _avg_hc(conn, start, end)
        by_year.append({"year": y, "exits": len(ys), "voluntary": sum(e["exit_type"] == "Voluntary" for e in ys),
                        "involuntary": sum(e["exit_type"] == "Involuntary" for e in ys), "contractual": sum(e["exit_type"] == "Contractual" for e in ys),
                        "other": sum(e["exit_type"] not in ("Voluntary", "Involuntary", "Contractual") for e in ys),
                        "avg_headcount": avg, "rate_pct": _rate(len(ys), avg), "partial": end != f"{y}-12-31"})
    # by group, trailing 12 months
    t0 = f"{int(as_of[:4]) - 1}{as_of[4:]}"
    recent = [e for e in exits if t0 < e["exit_date"] <= as_of]
    from .metrics import by_group
    g0, g1 = by_group(conn, t0), by_group(conn, as_of)
    groups = []
    for g in sorted(set(g0) | set(g1) | {e["grp"] for e in recent if e["grp"]}):
        n = sum(e["grp"] == g for e in recent)
        avg = (g0.get(g, 0) + g1.get(g, 0)) / 2
        groups.append({"group": g, "exits": n, "avg_headcount": avg, "rate_pct": _rate(n, avg), "suppressed": avg < k})
    for r in groups:
        if r["suppressed"]:
            r["rate_pct"] = None
    # tenure buckets & early attrition (cohort: hired >= early_months before as_of)
    buckets = [("6개월 미만", 0, 6), ("6–12개월", 6, 12), ("1–2년", 12, 24), ("2–3년", 24, 36), ("3년 이상", 36, 10**6)]
    tenure = [{"bucket": b, "exits": sum(lo <= e["tenure_months"] < hi for e in exits)} for b, lo, hi in buckets]
    cutoff_hire = f"{int(as_of[:4]) - early_months // 12}{as_of[4:]}" if early_months % 12 == 0 else as_of
    cohort = [dict(r) for r in conn.execute("SELECT employee_id, hire_date, exit_date FROM employment_spells WHERE hire_date <= ?", (cutoff_hire,))]
    cohort_early = sum(1 for c in cohort if c["exit_date"] and _months(c["hire_date"], c["exit_date"]) < early_months)
    # reasons: official vs interview primary (unknown stays unknown)
    official = {}
    for e in exits:
        official[e["exit_reason"] or "미기록"] = official.get(e["exit_reason"] or "미기록", 0) + 1
    names = {r["code"]: r["name_ko"] for r in conn.execute("SELECT code, name_ko FROM exit_reason_categories")}
    primary = {}
    for e in exits:
        i = iv.get(e["spell_id"])
        key = names.get(i["primary_reason"], "미확인") if i and i["status"] == "CONDUCTED" and i["primary_reason"] else "미확인 (면담 없음·사유 미확인)"
        primary[key] = primary.get(key, 0) + 1
    conducted = [i for i in iv.values() if i["status"] == "CONDUCTED"]
    vol = [e for e in exits if e["exit_type"] == "Voluntary"]
    assessed = [iv[e["spell_id"]] for e in exits if e["spell_id"] in iv and iv[e["spell_id"]]["regrettable"] is not None]
    attempted = [i for i in iv.values() if i["retention_attempted"] == 1]
    # channel early attrition (hires via TO with accepted candidate channel)
    ch = {}
    for r in conn.execute("""SELECT c.channel, s.hire_date, s.exit_date FROM requisitions r JOIN candidates c ON c.candidate_id=r.accepted_candidate_id
                             JOIN employment_spells s ON s.employee_id=r.filled_employee_id WHERE s.hire_date <= ?""", (cutoff_hire,)):
        x = ch.setdefault(r["channel"], {"channel": r["channel"], "hires": 0, "early_exits": 0})
        x["hires"] += 1
        x["early_exits"] += 1 if r["exit_date"] and _months(r["hire_date"], r["exit_date"]) < early_months else 0
    channels = sorted(ch.values(), key=lambda x: -x["hires"])
    for c in channels:
        c["early_rate_pct"] = _rate(c["early_exits"], c["hires"]) if c["hires"] >= k else None
    # exits within 90 days after a transfer (descriptive only)
    after_transfer = conn.execute("""SELECT COUNT(DISTINCT s.spell_id) FROM employment_spells s JOIN transfer_events t ON t.employee_id=s.employee_id
        AND t.effective_date < s.exit_date AND julianday(s.exit_date) - julianday(t.effective_date) <= 90 WHERE s.exit_date <= ?""", (as_of,)).fetchone()[0]
    transferred = conn.execute("SELECT COUNT(DISTINCT employee_id) FROM transfer_events WHERE effective_date <= ?", (as_of,)).fetchone()[0]
    monthly = []
    y, m = int(as_of[:4]) - 2, int(as_of[5:7])
    for _ in range(24):
        m += 1
        if m > 12:
            y, m = y + 1, 1
        ms = f"{y}-{m:02d}"
        n = sum(e["exit_date"][:7] == ms for e in exits)
        monthly.append({"month": ms, "exits": n, "voluntary": sum(e["exit_date"][:7] == ms and e["exit_type"] == "Voluntary" for e in exits)})
    return {
        "as_of": as_of, "observation": f"{exits[0]['exit_date'] if exits else '-'} ~ {as_of}", "total_exits": len(exits), "min_group_size": k,
        "definitions": {
            "rate": "퇴사율 = 기간 퇴사 수 / ((기초 재직 + 기말 재직) / 2) × 100. 진행 중 연도는 부분 기간",
            "early": f"조기퇴사 = 입사 후 {early_months}개월 미만 퇴사. 코호트 조기퇴사율 = {cutoff_hire} 이전 입사자 중 {early_months}개월 내 퇴사 비율",
            "reasons": "공식 사유(퇴사 처리 시 입력)와 면담 주요 사유를 구분. 면담이 없거나 사유를 확인하지 못한 경우 '미확인'(추정하지 않음)",
            "regrettable": "Regrettable = 면담 기록에서 '회사가 유지하고 싶었던 인재'로 표시된 퇴사. 미평가 건은 분모에서 제외하고 건수 별도 표시",
            "groups": f"그룹별 최근 12개월({t0} ~ {as_of}), 평균 인원 {k}명 미만 그룹은 비율 비공개",
            "transfer": "인사발령 후 90일 내 퇴사 건수는 기술 통계이며 발령이 퇴사의 원인이라는 뜻이 아님",
            "cost": "조기퇴사자 채용 비용: 채용 비용 데이터가 없어 산출하지 않음(채용 비용 모듈 구현 후 제공)",
        },
        "by_year": by_year, "monthly": monthly, "by_group_12m": groups, "tenure": tenure,
        "early": {"exits_under": sum(e["early"] for e in exits), "share_of_exits_pct": _rate(sum(e["early"] for e in exits), len(exits)),
                  "cohort_hires": len(cohort), "cohort_early_exits": cohort_early, "cohort_rate_pct": _rate(cohort_early, len(cohort)),
                  "median_tenure_months": statistics.median([e["tenure_months"] for e in exits]) if exits else None},
        "official_reasons": [{"reason": k_, "exits": v} for k_, v in sorted(official.items(), key=lambda x: -x[1])],
        "interview_primary_reasons": [{"reason": k_, "exits": v} for k_, v in sorted(primary.items(), key=lambda x: -x[1])],
        "interviews": {"exits": len(exits), "conducted": len(conducted), "declined": sum(i["status"] == "DECLINED" for i in iv.values()),
                       "not_conducted": sum(i["status"] == "NOT_CONDUCTED" for i in iv.values()), "no_record": len(exits) - len([e for e in exits if e["spell_id"] in iv]),
                       "rate_pct": _rate(len(conducted), len(exits))},
        "regrettable": {"voluntary_exits": len(vol), "assessed": len(assessed), "regrettable": sum(i["regrettable"] == 1 for i in assessed),
                        "rate_of_assessed_pct": _rate(sum(i["regrettable"] == 1 for i in assessed), len(assessed))},
        "retention": {"attempted": len(attempted), "retained": sum(i["retention_result"] == "RETAINED" for i in attempted),
                      "declined": sum(i["retention_result"] == "DECLINED" for i in attempted), "unknown": sum(i["retention_result"] in (None, "NA") for i in attempted)},
        "channels": channels,
        "after_transfer": {"exits_within_90d_after_transfer": after_transfer, "employees_ever_transferred": transferred},
        "hiring_cost_of_early_leavers": None,
    }
