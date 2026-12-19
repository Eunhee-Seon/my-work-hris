"""Demo-only history for the synthetic_v2 DB, so 연도별 추적 and 등급 결정 과정 have realistic content.
Opt-in (`py -m app.cli demo-history --profile synthetic_v2`, and the demo export). The seed CSVs are never touched;
this rewrites the demo DB only, and `verify` against the seed is not meant for a DB after this step.

- Annual raises (each year's common effective date) are regenerated from a synthetic yearly policy table:
  base rate per year + grade add-on (%p) by the previous year's FINAL grade, small noise, floor 0. Later off-cycle changes
  keep their original ratio, so each person's chain stays consistent. Hire offers are unchanged.
- One APPLIED salary round per policy year carries that plan; its lines point at the compensation rows, and annual rows get
  an explicit review link (comp_change_details) to the grade used.
- Grade paths: for past FINAL reviews, self -> leader -> calibration 1차 (sometimes 2차) -> final, ending at the stored grade.
All of it is labelled 합성 예시 and written by the system account. Not a company policy and not a model of one.
"""
from __future__ import annotations

import json
import random
from collections import Counter

from .db import transaction
from .services import perfcomp as PC

SYS = "SYS-SYNTHETIC-V2"
LABEL = "합성 예시 — 데모 화면용 가상 정책표 (실제 정책 아님)"
# year: (base %, grade add-on %p, why — a fictional business context for the demo)
POLICY = {
    2023: (4.0, {"S": 4.0, "A": 2.0, "B": 0.0, "C": -2.0, "D": -4.0}, "평년 수준"),
    2024: (2.5, {"S": 3.0, "A": 1.5, "B": 0.0, "C": -1.5, "D": -2.5}, "긴축 — 매출 둔화 가정"),
    2025: (5.0, {"S": 5.0, "A": 2.5, "B": 0.0, "C": -2.0, "D": -5.0}, "투자 유치 후 시장 대응 가정"),
    2026: (3.5, {"S": 4.0, "A": 2.0, "B": 0.0, "C": -1.5, "D": -3.5}, "평년 복귀"),
}
EXEC_ADJ = -1.0          # executives: base − 1.0%p (pay set separately in many companies; demo only)
NOISE = 0.2


def _unit(cur):
    return 10_000 if cur == "KRW" else 100


def _rounds(conn, today: str) -> int:
    rows = [dict(r) for r in conn.execute("SELECT * FROM compensation_history ORDER BY employee_id, valid_from")]
    by_emp: dict[str, list] = {}
    for r in rows:
        by_emp.setdefault(r["employee_id"], []).append(r)
    # the common effective date of each policy year = most frequent start date of a raise that year
    eff = {}
    for y in POLICY:
        c = Counter(r["valid_from"] for r in rows if r["valid_from"][:4] == str(y))
        if c and c.most_common(1)[0][1] >= 5 and c.most_common(1)[0][0] < today:
            eff[y] = c.most_common(1)[0][0]
    det = {r["comp_id"]: dict(r) for r in conn.execute("SELECT * FROM comp_change_details")}
    grade_of = {r["review_id"]: r["final_grade"] for r in conn.execute("SELECT review_id, final_grade FROM performance_reviews WHERE status='FINAL'")}
    prev_review = {(r["employee_id"], r["year"]): r["review_id"] for r in conn.execute("SELECT employee_id, year, review_id FROM performance_reviews WHERE status='FINAL'")}
    lines: dict[int, list] = {y: [] for y in eff}
    for y, d in eff.items():
        base, add, why = POLICY[y]
        pos = PC.positions_at(conn, d)
        usd = conn.execute("SELECT rate_to_krw FROM fx_rates WHERE currency='USD' AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (d, d)).fetchone()
        plan = {"position": {p: base + (EXEC_ADJ if p == "EXEC" else 0) for p in PC.POSITIONS}, "grade_bonus": add}
        conn.execute("""INSERT INTO salary_rounds(round_id, year, name, effective_date, review_year, fx_usd_krw, fx_basis_date, status, note, created_by, created_at, plan_json)
                        VALUES (?,?,?,?,?,?,?, 'DRAFT', ?, ?, ?, ?)""",
                     (f"RD-DEMO-{y}", y, f"{y} 정기 연봉조정 (합성 예시)", d, y - 1, usd and usd[0], usd and d, f"{LABEL} · 기본 {base}% — {why}",
                      SYS, f"{y}-02-15T00:00:00+00:00", json.dumps(plan)))
    for eid, hs in by_emp.items():
        new_prev = None
        for i, h in enumerate(hs):
            if i == 0:
                new_prev = h["annual_base"]
                continue
            o = hs[i - 1]
            y = int(h["valid_from"][:4])
            annual = eff.get(y) == h["valid_from"] and h["annual_base"] > o["annual_base"] and h["currency"] == o["currency"]
            if annual:
                dt = det.get(h["comp_id"]) or {}
                rid = dt.get("review_id") or prev_review.get((eid, y - 1))
                g = grade_of.get(rid)
                base, add, _ = POLICY[y]
                pos = PC.positions_at(conn, h["valid_from"]).get(eid, "MEMBER")
                pct = base + (add.get(g, 0.0) if g else 0.0) + (EXEC_ADJ if pos == "EXEC" else 0) + random.Random(h["comp_id"]).uniform(-NOISE, NOISE)
                pct = max(0.0, round(pct, 1))
                nb = round(new_prev * (1 + pct / 100) / _unit(h["currency"])) * _unit(h["currency"])
                lines[y].append((eid, o["comp_id"], h, new_prev, nb, rid, g, pct))
                if h["comp_id"] in det:
                    if not dt.get("round_id"):
                        conn.execute("UPDATE comp_change_details SET round_id=? WHERE comp_id=?", (f"RD-DEMO-{y}", h["comp_id"]))
                else:
                    conn.execute("""INSERT INTO comp_change_details(comp_id, employee_id, change_types, reason, review_id, round_id, requested_by, approved_by, created_at)
                                    VALUES (?,?,?,?,?,?,?,?,?)""", (h["comp_id"], eid, json.dumps(["PERF_MERIT"] if g else ["GENERAL"]),
                                    "정기 연봉조정 (합성 예시)", rid if g else None, f"RD-DEMO-{y}", SYS, SYS, h["valid_from"] + "T00:00:00+00:00"))
            elif o["currency"] == h["currency"] and o["annual_base"]:
                nb = round(new_prev * h["annual_base"] / o["annual_base"] / _unit(h["currency"])) * _unit(h["currency"])
            else:
                nb = h["annual_base"]
            if nb != h["annual_base"]:
                conn.execute("UPDATE compensation_history SET annual_base=?, row_version=row_version+1 WHERE comp_id=?", (nb, h["comp_id"]))
            new_prev = nb
    for y, ls in lines.items():
        for eid, prev_id, h, cur, nb, rid, g, pct in ls:
            pbb = conn.execute("SELECT annual_pbb_target FROM compensation_history WHERE comp_id=?", (prev_id,)).fetchone()[0]
            conn.execute("""INSERT INTO salary_round_lines(round_id, employee_id, base_comp_id, currency, current_base, current_pbb, review_id, link_review,
                            new_base, new_pbb_target, change_types, comment, result_comp_id, base_pct) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (f"RD-DEMO-{y}", eid, prev_id, h["currency"], cur, pbb, rid, 1 if g else 0, nb, h["annual_pbb_target"],
                          json.dumps(["PERF_MERIT"] if g else ["GENERAL"]), "합성 예시", h["comp_id"], pct))
        conn.execute("UPDATE salary_rounds SET status='APPLIED', applied_at=? WHERE round_id=?", (eff[y] + "T00:00:00+00:00", f"RD-DEMO-{y}"))
    return len(eff)


def _paths(conn) -> int:
    gs = PC.grades(conn)                      # best first
    at = lambda i: gs[max(0, min(len(gs) - 1, i))]
    n = 0
    for r in conn.execute("SELECT review_id, year, final_grade, finalized_date FROM performance_reviews WHERE status='FINAL' ORDER BY review_id").fetchall():
        rid, y = r["review_id"], r["year"]
        if conn.execute("SELECT 1 FROM review_grade_steps WHERE review_id=?", (rid,)).fetchone():
            continue
        rng = random.Random(rid)
        revs = conn.execute("SELECT before_json, after_json, reason, revision_no FROM performance_review_revisions WHERE review_id=? ORDER BY revision_no", (rid,)).fetchall()
        first_final = json.loads(revs[0]["before_json"])["final_grade"] if revs else r["final_grade"]
        f = gs.index(first_final)
        leader = at(f + rng.choice([0, 0, 0, 0, 0, 0, -1, 1]))
        self_ = at(gs.index(leader) + rng.choice([-1, -1, 0, 0, 0, 1]))
        steps = [("SELF", 1, self_, None, f"{y}-12-05"), ("LEADER", 1, leader, None, f"{y}-12-12")]
        cal1 = first_final if rng.random() < 0.8 else leader
        steps.append(("CALIBRATION", 1, cal1, "본부 1차 회의 (합성 예시)", f"{y}-12-19"))
        if cal1 != first_final:
            steps.append(("CALIBRATION", 2, cal1, "전사 2차 회의 시작 (합성 예시)", f"{y}-12-26"))
            steps.append(("CALIBRATION", 2, first_final, "전사 2차 회의 — 분포 조정 (합성 예시)", f"{y}-12-26"))
        steps.append(("FINAL", 1, first_final, None, r["finalized_date"]))
        for v in revs:
            steps.append(("FINAL", 1, json.loads(v["after_json"])["final_grade"], f"확정 후 정정 {v['revision_no']}회: {v['reason']}", r["finalized_date"]))
        for st, rn, g, note, d in steps:
            conn.execute("INSERT INTO review_grade_steps(review_id, stage, round_no, grade, note, entered_by, entered_at) VALUES (?,?,?,?,?,?,?)",
                         (rid, st, rn, g, note, SYS, d + "T09:00:00+00:00"))
        last_cal = [s for s in steps if s[0] == "CALIBRATION"][-1]
        conn.execute("""INSERT INTO review_calibrations(review_id, self_grade, proposed_grade, calibrated_grade, note, updated_by, updated_at) VALUES (?,?,?,?,?,?,?)
                        ON CONFLICT(review_id) DO NOTHING""", (rid, self_, leader, last_cal[2], last_cal[3], SYS, last_cal[4] + "T09:00:00+00:00"))
        n += 1
    return n


def _contracts(conn) -> int:
    """Two labelled fictional platform contracts showing other fee models: % of base (VAT excluded) and a prepaid hire package."""
    rows = [("CH-DEMO-PF", "PeopleBoard 플랫폼 (가상)", "VC-DEMO-PF-2026", "PCT_OF_BASE", 7.0, None, "채용 플랫폼 — 입사자 기본연봉의 7%, VAT 별도 (합성 예시)"),
            ("CH-DEMO-PP", "TalentPass 선급 TO (가상)", "VC-DEMO-PP-2026", "OTHER", 35000000.0, 10, "TO 10명분 선급 3,500만원, VAT 별도, 미사용분 이월·환불 없음 (합성 예시)")]
    for ch, name, k, basis, fv, pack, note in rows:
        conn.execute("INSERT INTO recruit_channels(channel_id, name, channel_type, note) VALUES (?,?,'JOB_BOARD',?)", (ch, name, LABEL))
        conn.execute("""INSERT INTO channel_contracts(contract_id, channel_id, vendor, fee_basis, fee_value, currency, start_date, end_date, guarantee_days, note,
                        created_by, created_at, vat_mode, prepaid_hires) VALUES (?,?,?,?,?,'KRW','2026-01-01','2027-01-01',NULL,?,?,?, 'EXCLUDED', ?)""",
                     (k, ch, name, basis, fv, note, SYS, "2026-01-01T00:00:00+00:00", pack))
    return len(rows)


def load(conn) -> dict:
    if conn.execute("SELECT value FROM app_settings WHERE key='seed_profile'").fetchone()[0] != "synthetic_v2":
        raise SystemExit("demo history is for the synthetic_v2 demo DB only")
    today, out = PC._today(conn), {}
    has = lambda k: conn.execute("SELECT 1 FROM app_settings WHERE key=?", (k,)).fetchone()
    with transaction(conn):
        if not has("demo_history"):
            out |= {"rounds": _rounds(conn, today), "grade_paths": _paths(conn)}
            conn.execute("INSERT INTO app_settings(key, value, description, source) VALUES ('demo_history', ?, ?, 'DEMO_HISTORY')",
                         (today, "합성 예시: 과거 연봉조정 라운드(실적 역산) + 과거 평가 등급 결정 과정"))
        if not has("demo_contracts"):
            out["contracts"] = _contracts(conn)
            conn.execute("INSERT INTO app_settings(key, value, description, source) VALUES ('demo_contracts', ?, ?, 'DEMO_HISTORY')",
                         (today, "합성 예시: 채용 플랫폼 계약(연봉 % · VAT 별도, 선급 TO 패키지)"))
    return out or {"status": "already-loaded"}
