"""Demo-only history for the synthetic_v2 DB: past salary-round plans and review grade paths, so the 연도별 추적 and
등급 결정 과정 screens have something to show. Opt-in (`py -m app.cli demo-history --profile synthetic_v2`, and the demo export).

- Salary rounds: one APPLIED round per past year with a common effective date. The plan is back-calculated from that year's
  synthetic raises (median % by position; grade add-on = median of explicitly linked grade − median of all linked), and the
  lines point at the existing compensation rows. Nothing in compensation_history / comp_change_details is changed.
- Grade paths: for past FINAL reviews, self -> leader -> calibration 1차 (sometimes 2차) -> final, ending at the stored grade.
All rows are labelled 합성 예시 and written by the system account. Not a company policy and not a model of one.
"""
from __future__ import annotations

import json
import random
import statistics
from collections import Counter

from .db import transaction
from .services import perfcomp as PC

SYS = "SYS-SYNTHETIC-V2"
LABEL = "합성 예시 — 데모 화면용, 그해 합성 인상 실적에서 역산한 값 (실제 정책 아님)"
MIN_N = 3


def _half(x: float) -> float:
    return round(x * 2) / 2


def _rounds(conn, today: str) -> int:
    hist = {e[0]: PC.comp_history(conn, e[0]) for e in conn.execute("SELECT DISTINCT employee_id FROM compensation_history")}
    ch = [h for hs in hist.values() for h in hs if h["kind"] == "CHANGE" and h["pct"] is not None and h["delta"] and h["valid_from"] < today]
    n = 0
    for y in sorted({h["valid_from"][:4] for h in ch}):
        ys = [h for h in ch if h["valid_from"][:4] == y]
        eff, cnt = Counter(h["valid_from"] for h in ys).most_common(1)[0]
        if cnt < 5:
            continue
        rows = [h for h in ys if h["valid_from"] == eff]
        pos = PC.positions_at(conn, eff)
        by_pos = {}
        for h in rows:
            by_pos.setdefault(pos.get(h["employee_id"], "MEMBER"), []).append(h["pct"])
        plan_pos = {p: _half(statistics.median(v)) for p, v in by_pos.items() if len(v) >= MIN_N}
        linked = [h for h in rows if h["review"] and h["review"].get("final_grade")]
        bonus = {}
        if len(linked) >= MIN_N:
            mid = statistics.median(h["pct"] for h in linked)
            for g in PC.grades(conn):
                v = [h["pct"] for h in linked if h["review"]["final_grade"] == g]
                if len(v) >= MIN_N:
                    bonus[g] = _half(statistics.median(v) - mid)
        rid = f"RD-DEMO-{y}"
        usd = conn.execute("SELECT rate_to_krw FROM fx_rates WHERE currency='USD' AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", (eff, eff)).fetchone()
        conn.execute("""INSERT INTO salary_rounds(round_id, year, name, effective_date, review_year, fx_usd_krw, fx_basis_date, status, note, created_by, created_at, plan_json)
                        VALUES (?,?,?,?,?,?,?, 'DRAFT', ?, ?, ?, ?)""",
                     (rid, int(y), f"{y} 정기 연봉조정 (합성 예시)", eff, int(y) - 1, usd and usd[0], usd and eff, LABEL, SYS, f"{y}-02-15T00:00:00+00:00",
                      json.dumps({"position": plan_pos, "grade_bonus": bonus})))
        for h in rows:
            prev = conn.execute("SELECT comp_id, annual_pbb_target FROM compensation_history WHERE employee_id=? AND valid_to=?", (h["employee_id"], eff)).fetchone()
            if not prev:
                continue
            ref = h["review"] or conn.execute("""SELECT review_id FROM performance_reviews WHERE employee_id=? AND status='FINAL' AND finalized_date < ?
                                                 ORDER BY year DESC""", (h["employee_id"], eff)).fetchone()
            conn.execute("""INSERT INTO salary_round_lines(round_id, employee_id, base_comp_id, currency, current_base, current_pbb, review_id, link_review,
                            new_base, new_pbb_target, change_types, comment, result_comp_id, base_pct) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (rid, h["employee_id"], prev["comp_id"], h["currency"], h["prev_base"], prev["annual_pbb_target"],
                          ref and ref["review_id"], 1 if h["review"] else 0, h["annual_base"], h["annual_pbb_target"],
                          json.dumps(["PERF_MERIT"] if h["review"] else ["GENERAL"]), "합성 예시", h["comp_id"], h["pct"]))
        conn.execute("UPDATE salary_rounds SET status='APPLIED', applied_at=? WHERE round_id=?", (eff + "T00:00:00+00:00", rid))
        n += 1
    return n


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


def load(conn) -> dict:
    if conn.execute("SELECT value FROM app_settings WHERE key='seed_profile'").fetchone()[0] != "synthetic_v2":
        raise SystemExit("demo history is for the synthetic_v2 demo DB only")
    if conn.execute("SELECT 1 FROM app_settings WHERE key='demo_history'").fetchone():
        return {"status": "already-loaded"}
    today = PC._today(conn)
    with transaction(conn):
        out = {"rounds": _rounds(conn, today), "grade_paths": _paths(conn)}
        conn.execute("INSERT INTO app_settings(key, value, description, source) VALUES ('demo_history', ?, ?, 'DEMO_HISTORY')",
                     (today, "합성 예시: 과거 연봉조정 라운드(실적 역산) + 과거 평가 등급 결정 과정"))
    return out
