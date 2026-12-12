"""Analytics snapshot (aggregates only). build -> quality -> independent SQL verify -> publish (or FAILED, keep last good).

No personal rows, no raw pay per person. Sensitive aggregates (pay/performance by group) need n >= min_group_size_sensitive
with complementary suppression. Forecast = scenario with stated assumptions; no significance/causal claims.
"""
from __future__ import annotations

import json
import statistics
import uuid
from datetime import date, timedelta

from ..db import now_utc, transaction
from . import metrics as M
from .comp import monthly_ot_cap

DEFINITION_VERSION = "hr-metrics-v1"
PLAN = "2027-Q1-41"
CHANGE_THRESHOLD_PCT = 5.0  # operating threshold (assumption), not a statistical test


def _prev(d):
    return (date.fromisoformat(d) - timedelta(days=1)).isoformat()


def group_state(conn, d) -> dict[str, str]:
    return {r["employee_id"]: r["group_code"] for r in conn.execute(f"""
        SELECT a.employee_id, o.group_code FROM assignments a JOIN organizations o USING(org_id)
        WHERE a.assignment_type='PRIMARY' AND a.valid_from <= :d AND (a.valid_to IS NULL OR :d < a.valid_to)
          AND a.employee_id IN ({M.ACTIVE})""", {"d": d})}


def contribution(conn, start: str, end: str) -> dict:
    """Per-group decomposition between end-of-day(start-1) and end: hires in, exits out, transfers in/out. Sum = net change."""
    s0, s1 = group_state(conn, _prev(start)), group_state(conn, end)
    groups = sorted(set(s0.values()) | set(s1.values()))
    rows = {g: {"group": g, "opening": 0, "hire_in": 0, "exit_out": 0, "transfer_in": 0, "transfer_out": 0, "closing": 0} for g in groups}
    for g in s0.values():
        rows[g]["opening"] += 1
    for g in s1.values():
        rows[g]["closing"] += 1
    for eid in set(s0) | set(s1):
        a, b = s0.get(eid), s1.get(eid)
        if a == b:
            continue
        if a is None:
            rows[b]["hire_in"] += 1
        elif b is None:
            rows[a]["exit_out"] += 1
        else:
            rows[a]["transfer_out"] += 1
            rows[b]["transfer_in"] += 1
    out = []
    for r in rows.values():
        r["net"] = r["closing"] - r["opening"]
        r["reconciles"] = r["opening"] + r["hire_in"] - r["exit_out"] + r["transfer_in"] - r["transfer_out"] == r["closing"]
        out.append(r)
    tot = {k: sum(r[k] for r in out) for k in ("opening", "hire_in", "exit_out", "transfer_in", "transfer_out", "closing", "net")}
    return {"start": start, "end": end, "rows": out, "total": tot,
            "transfers_net_zero": tot["transfer_in"] == tot["transfer_out"],
            "note": "그룹 단위 순변화 분해. 기간 내 입사 후 퇴사자는 순효과 0으로 제외. 원인(인과) 해석 금지."}


def change(conn, monthly: list[dict]) -> dict:
    complete = [m for m in monthly if not m["partial"]]
    cur, prev = complete[-1], complete[-2]
    out = []
    for k in ("headcount", "hires", "exits", "turnover_pct"):
        a, b = prev[k], cur[k]
        rel = None if not a else round((b - a) / a * 100, 2)
        out.append({"metric": k, "previous": a, "current": b, "abs_change": None if a is None or b is None else round(b - a, 2),
                    "rel_change_pct": rel, "denominator_zero": not a,
                    "small_sample": k in ("hires", "exits") and max(a or 0, b or 0) < 10,
                    "over_threshold": rel is not None and abs(rel) >= CHANGE_THRESHOLD_PCT})
    partial = monthly[-1] if monthly[-1]["partial"] else None
    return {"previous_period": prev["start"][:7], "current_period": cur["start"][:7], "threshold_pct": CHANGE_THRESHOLD_PCT,
            "items": out, "partial_month": partial and {"period": partial["start"][:7], "as_of": partial["as_of"],
                                                       "hires": partial["hires"], "exits": partial["exits"]},
            "note": "임계치는 운영 기준(가정). 통계적 유의성 판단 아님. 부분 월은 완결 월과 직접 비교하지 않음."}


def suppress(rows: list[dict], n_key: str, value_keys: list[str], k: int) -> list[dict]:
    small = [r for r in rows if r[n_key] < k]
    if len(small) == 1 and len(rows) > 1:   # complementary suppression: hide the next smallest too
        nxt = sorted([r for r in rows if r[n_key] >= k], key=lambda r: r[n_key])[0]
        small.append(nxt)
    for r in rows:
        r["suppressed"] = r in small
        if r["suppressed"]:
            for v in value_keys:
                r[v] = None
    return rows


def recruiting(conn, as_of: str) -> dict:
    rec = M.recruitment(conn, PLAN, as_of)
    filled_done = conn.execute("""SELECT COUNT(*) FROM requisitions r JOIN employment_spells s ON s.employee_id=r.filled_employee_id
        WHERE r.plan_id=? AND r.status='Filled' AND s.hire_date <= ?""", (PLAN, as_of)).fetchone()[0]
    stages = {r["stage"]: r["n"] for r in conn.execute("""SELECT e.stage, COUNT(DISTINCT e.candidate_id) n FROM candidate_stage_events e
        JOIN requisitions r USING(requisition_id) WHERE r.plan_id=? GROUP BY e.stage""", (PLAN,))}
    channels = [dict(r) for r in conn.execute("""SELECT c.channel, COUNT(*) applicants, SUM(c.current_stage='Joined') joined
        FROM candidates c JOIN requisitions r USING(requisition_id) WHERE r.plan_id LIKE 'HIST-%' GROUP BY c.channel ORDER BY applicants DESC""")]
    return {**rec, "fill_rate_definition": "Filled 이면서 입사일 <= 기준일인 TO / 승인 TO. Accepted는 계획이며 충원 아님",
            "filled_and_started": filled_done, "fill_rate_started_pct": filled_done / rec["approved"] * 100 if rec["approved"] else None,
            "funnel_candidates_reached_stage": stages, "status_term_map": {"Sourcing": "Applied(후보자 단계)"},
            "historical_channels": channels, "channel_note": "채널별 합류 비율은 관측 기술통계. 채널 효과(인과) 주장 금지"}


def forecast(conn, as_of: str) -> dict:
    """Scenario. Future-dated hires/exits already recorded as spells count once; their planned events are Completed."""
    base = M.forecast(conn, PLAN, as_of)
    horizon = base["horizon"]
    fut_h = conn.execute("SELECT COUNT(*) FROM employment_spells WHERE hire_date > ? AND hire_date <= ?", (as_of, horizon)).fetchone()[0]
    fut_x = conn.execute("SELECT COUNT(*) FROM employment_spells WHERE exit_date > ? AND exit_date <= ?", (as_of, horizon)).fetchone()[0]
    adj = fut_h - fut_x
    for k in ("confirmed_headcount", "expected_headcount", "full_plan_headcount", "target_headcount_if_all_hires_and_only_known_exits"):
        base[k] = round(base[k] + adj, 2)
    base.update({"recorded_future_hires": fut_h, "recorded_future_exits": fut_x,
                 "assumptions": "Offer/Interview/Sourcing 전환확률은 가정값(과거 데이터 추정 아님), 확정 퇴사 외 이탈 미반영"})
    return base


def compensation(conn, as_of: str, k: int) -> dict:
    rows = [dict(r) for r in conn.execute(f"""
        SELECT o.group_code grp, COUNT(DISTINCT c.employee_id) n, ROUND(SUM(c.annual_base*fx.rate_to_krw)) base_krw,
               ROUND(SUM(c.annual_pbb_target*fx.rate_to_krw)) pbb_target_krw
        FROM compensation_history c JOIN fx_rates fx ON fx.currency=c.currency AND fx.valid_from<=:d AND (fx.valid_to IS NULL OR :d<fx.valid_to)
        JOIN assignments a ON a.employee_id=c.employee_id AND a.assignment_type='PRIMARY' AND a.valid_from<=:d AND (a.valid_to IS NULL OR :d<a.valid_to)
        JOIN organizations o ON o.org_id=a.org_id
        WHERE c.valid_from<=:d AND (c.valid_to IS NULL OR :d<c.valid_to) AND c.employee_id IN ({M.ACTIVE})
        GROUP BY o.group_code ORDER BY o.group_code""", {"d": as_of})]
    for r in rows:
        r["avg_base_krw"] = round(r["base_krw"] / r["n"]) if r["n"] else None
    rows = suppress(rows, "n", ["base_krw", "pbb_target_krw", "avg_base_krw"], k)
    paid = [dict(r) for r in conn.execute("""SELECT r.year, COUNT(*) n, SUM(b.amount*fx.rate_to_krw) paid_krw
        FROM bonus_payments b JOIN performance_reviews r USING(review_id) JOIN fx_rates fx ON fx.currency=b.currency
        AND fx.valid_from<=b.payment_date AND (fx.valid_to IS NULL OR b.payment_date<fx.valid_to)
        WHERE b.payment_status='PAID' GROUP BY r.year ORDER BY r.year""")]
    ot = conn.execute("SELECT employee_id, month, scheduled_weekdays, overtime_hours FROM attendance_monthly").fetchall()
    per_week = float(M.setting(conn, "base_includes_fixed_ot_hours_per_week"))
    over = [r for r in ot if r["overtime_hours"] > per_week * r["scheduled_weekdays"] / 5]
    pay = M.pay_run_rate_krw(conn, as_of)
    return {"as_of": as_of, "fx": "USD/KRW 1400 가상 고정", "total_base_run_rate_krw": pay["base"], "total_pbb_target_krw": pay["pbb"],
            "by_group": rows, "min_group_size": k, "bonus_paid_by_review_year": paid,
            "fixed_ot": {"hours_per_week_included_in_base": per_week, "attendance_months": len(ot), "months_over_cap": len(over),
                         "cap_rule": "월 한도 = 주 12시간 × (해당 월 소정 근무일 / 5). 초과분만 별도 정산 대상",
                         "limitation": "월 단위 근태라 주별 한도 위반은 판정 불가. 근태 시드는 가상·조회 전용"},
            "note": "Base는 run-rate(실지급 인건비 아님), PBB 목표와 실지급 분리, 주식 수는 화폐가치 아님"}


def rnd(conn, as_of: str) -> dict:
    by_status = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM patents WHERE filed_date<=? GROUP BY status", (as_of,))}
    by_year = [dict(r) for r in conn.execute("""SELECT substr(filed_date,1,4) year, COUNT(*) patents FROM patents WHERE filed_date<=? GROUP BY 1 ORDER BY 1""", (as_of,))]
    part = conn.execute("SELECT COUNT(*), COUNT(DISTINCT employee_id) FROM patent_inventors i JOIN patents p USING(patent_id) WHERE p.filed_date<=?", (as_of,)).fetchone()
    pub = conn.execute("SELECT COUNT(*) FROM publications WHERE published_date<=?", (as_of,)).fetchone()[0]
    pub_part = conn.execute("SELECT COUNT(*), COUNT(DISTINCT employee_id) FROM publication_authors a JOIN publications p USING(publication_id) WHERE p.published_date<=?", (as_of,)).fetchone()
    by_group = [dict(r) for r in conn.execute("""SELECT o.group_code grp, COUNT(DISTINCT i.patent_id) patents_with_inventor
        FROM patent_inventors i JOIN patents p USING(patent_id) JOIN assignments a ON a.employee_id=i.employee_id AND a.assignment_type='PRIMARY'
        AND a.valid_from<=p.filed_date AND (a.valid_to IS NULL OR p.filed_date<a.valid_to) JOIN organizations o ON o.org_id=a.org_id
        WHERE p.filed_date<=? GROUP BY o.group_code ORDER BY 2 DESC""", (as_of,))]
    projects = [dict(r) for r in conn.execute("""SELECT p.project_id, p.name, p.status, COUNT(m.employee_id) members FROM research_projects p
        LEFT JOIN project_members m ON m.project_id=p.project_id AND m.start_date<=? AND (m.end_date IS NULL OR ?<m.end_date) GROUP BY p.project_id""", (as_of, as_of))]
    return {"patents_unique": sum(by_status.values()), "patents_by_status": by_status, "patents_by_filed_year": by_year,
            "inventor_participations": part[0], "unique_inventors": part[1], "publications_unique": pub,
            "author_participations": pub_part[0], "unique_authors": pub_part[1], "patents_by_inventor_group": by_group, "projects": projects,
            "note": "고유 건수와 참여 건수 분리. 그룹별 수는 공동발명 시 중복되어 합이 전체보다 클 수 있음. 기여율 가중치 미합의"}


def performance(conn, k: int) -> dict:
    dist = [dict(r) for r in conn.execute("""SELECT year, final_grade grade, COUNT(*) n FROM performance_reviews WHERE status='FINAL'
        GROUP BY year, final_grade ORDER BY year, final_grade""")]
    pending = [dict(r) for r in conn.execute("SELECT year, status, COUNT(*) n FROM performance_reviews WHERE status<>'FINAL' GROUP BY year, status")]
    return {"final_distribution": dist, "not_final": pending, "min_group_size": k,
            "note": "FINAL만 분포 집계, 진행 중 평가는 별도. 평가로 급여 자동 결정 안 함"}


def build(conn, as_of: str | None = None) -> dict:
    as_of = as_of or M.setting(conn, "cutoff")
    k = int(M.setting(conn, "min_group_size_sensitive"))
    monthly = M.monthly(conn, 2022, as_of)
    ytd_start = f"{as_of[:4]}-01-01"
    return {
        "schema": "nexora-hr-snapshot/1", "synthetic": True, "as_of": as_of, "definition_version": DEFINITION_VERSION,
        "generated_at": now_utc(), "units": {"headcount": "명(사번 distinct)", "money": "KRW (USD×1400 가상)", "stock": "주"},
        "overview": {**M.snapshot(conn, as_of), "stock_holders": M.stock_holders(conn, as_of),
                     "terminated_total": conn.execute("SELECT COUNT(*) FROM employment_spells WHERE exit_date<=?", (as_of,)).fetchone()[0]},
        "trends": [{k2: m[k2] for k2 in ("start", "as_of", "partial", "opening", "hires", "exits", "headcount", "turnover_pct", "on_leave", "groups")} for m in monthly],
        "change": change(conn, monthly),
        "contribution_ytd": contribution(conn, ytd_start, as_of),
        "recruiting": recruiting(conn, as_of),
        "forecast": forecast(conn, as_of),
        "compensation": compensation(conn, as_of, k),
        "rnd": rnd(conn, as_of),
        "performance": performance(conn, k),
        "definitions": [dict(r) for r in conn.execute("SELECT * FROM metric_definitions")],
        "limits": ["100% 합성 데이터", "근무국가 이력은 정적 가정", "직책 이력은 리더 이력만, 그 외 공란", "근태 시드는 휴직 미반영(WARN)",
                   "예측은 가정 기반 시나리오", "인과·유의성 주장 없음"],
    }


def publish(conn, as_of: str | None = None) -> dict:
    from verify.independent_sql import verify_snapshot
    from verify.quality import run_quality
    q = run_quality(conn, persist=True, as_of=as_of)
    payload = build(conn, as_of)
    v = verify_snapshot(conn, payload)
    ok = q["summary"]["fail"] == 0 and v["mismatches"] == 0
    run_id = "SNP-" + uuid.uuid4().hex[:10]
    payload["quality"] = q["summary"]
    payload["verification"] = {"checked": v["checked"], "mismatches": v["mismatches"]}
    with transaction(conn):
        conn.execute("INSERT INTO snapshot_runs VALUES (?,?,?,?,?,?,?,?)",
                     (run_id, payload["as_of"], DEFINITION_VERSION, now_utc(), "PUBLISHED" if ok else "FAILED", q["summary"]["run_id"],
                      json.dumps(v, ensure_ascii=False), json.dumps(payload, ensure_ascii=False, default=str)))
    return {"run_id": run_id, "status": "PUBLISHED" if ok else "FAILED", "quality": q["summary"], "verify": {"checked": v["checked"], "mismatches": v["mismatches"]}}


def latest(conn, published_only=True):
    r = conn.execute(f"""SELECT * FROM snapshot_runs {"WHERE status='PUBLISHED'" if published_only else ""} ORDER BY created_at DESC, rowid DESC LIMIT 1""").fetchone()
    return dict(r) if r else None


PUBLIC_SECTIONS = ("schema", "synthetic", "as_of", "definition_version", "generated_at", "units", "overview", "trends", "change",
                   "contribution_ytd", "recruiting", "forecast", "rnd", "definitions", "limits", "quality", "verification")


def public_payload(payload: dict) -> dict:
    """Public build: synthetic aggregates only; no compensation/performance sections, no ids of people."""
    out = {k: payload[k] for k in PUBLIC_SECTIONS if k in payload}
    out["overview"] = {k: v for k, v in out["overview"].items() if not k.startswith("annual_")}
    return out
