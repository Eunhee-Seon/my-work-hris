"""인력 구성 (People Analytics 요약): live aggregates over existing tables, one row per employee id (DISTINCT), on-leave counted as active.

No new tables. A field the DB does not hold (e.g. gender) is returned as "미확인" — never inferred.
Distributions for a selection smaller than min_group_size_sensitive are suppressed for personal attributes (age).
"""
from __future__ import annotations

import statistics
from collections import Counter
from datetime import date

from ..auth import org_subtree
from .metrics import ACTIVE, setting

TECH_FUNCTIONS = ("Hardware", "Software", "Deployment", "AI Service")
DEGREE_RANK = {"PhD": 5, "Master": 4, "Bachelor": 3, "Associate": 2, "HighSchool": 1}
DEGREE_KO = [("PhD", "박사"), ("Master", "석사"), ("Bachelor", "학사"), ("Associate", "전문학사"), ("HighSchool", "고졸")]


def _months(a: str, b: str) -> int:
    x, y = date.fromisoformat(a), date.fromisoformat(b)
    return max(0, (y.year - x.year) * 12 + y.month - x.month - (1 if y.day < x.day else 0))


def _bands(values, edges, labels):
    c = Counter()
    for v in values:
        c[next(l for e, l in zip(edges + [float("inf")], labels) if v < e)] += 1
    return [{"label": l, "n": c[l]} for l in labels]


def _gender(values, k):
    known = [v for v in values if v]
    if not known:
        return {"status": "미확인", "note": "성별 기록 없음 (추정하지 않음)"}
    if len(values) < k:
        return {"status": "비공개", "note": f"{k}명 미만 소집단"}
    f, m = known.count("F"), known.count("M")
    return {"status": "OK", "female": f, "male": m, "unknown": len(values) - len(known),
            "female_pct": round(f / len(values) * 100, 1), "male_pct": round(m / len(values) * 100, 1),
            "note": "가상 데모 속성 (남성 약 80% 목표로 생성)"}


def _top(counter: Counter, k=10):
    return [{"name": n, "n": v} for n, v in counter.most_common(k)]


def workforce(conn, d: str, org_id: str | None = None) -> dict:
    p = {"d": d}
    rows = conn.execute(f"""
        SELECT e.employee_id, e.employment_type, s.hire_date, a.org_id, a.job_title, o.function, w.work_country, pf.birth_date, pf.gender
        FROM employees e
        JOIN employment_spells s ON s.employee_id = e.employee_id AND s.hire_date <= :d AND (s.exit_date IS NULL OR :d < s.exit_date)
        LEFT JOIN assignments a ON a.employee_id = e.employee_id AND a.assignment_type = 'PRIMARY' AND a.valid_from <= :d AND (a.valid_to IS NULL OR :d < a.valid_to)
        LEFT JOIN organizations o ON o.org_id = a.org_id
        LEFT JOIN work_location_history w ON w.employee_id = e.employee_id AND w.valid_from <= :d AND (w.valid_to IS NULL OR :d < w.valid_to)
        LEFT JOIN employee_profiles pf ON pf.employee_id = e.employee_id
        WHERE e.employee_id IN ({ACTIVE})""", p).fetchall()
    if org_id:
        sub = org_subtree(conn, org_id, d)
        rows = [r for r in rows if r["org_id"] in sub]
    emp = {}
    for r in rows:                                  # DISTINCT employee id (first row wins if a source has overlaps)
        emp.setdefault(r["employee_id"], dict(r))
    ids = list(emp)
    n = len(ids)
    k = int(setting(conn, "min_group_size_sensitive"))
    q = ",".join("?" * n) or "''"

    # education: highest degree per person
    edu = {}
    for r in conn.execute(f"""SELECT x.employee_id, x.degree, x.major, COALESCE(dt.school_name, x.school_code) school
                              FROM education x LEFT JOIN education_details dt USING(education_id)
                              WHERE x.employee_id IN ({q}) AND (x.end_date IS NULL OR x.end_date <= ?)""", (*ids, d)):
        cur = edu.get(r["employee_id"])
        if not cur or DEGREE_RANK.get(r["degree"], 0) > DEGREE_RANK.get(cur["degree"], 0):
            edu[r["employee_id"]] = dict(r)
    deg = Counter(edu[i]["degree"] for i in ids if i in edu)
    degrees = [{"label": ko, "n": deg.get(code, 0)} for code, ko in DEGREE_KO] + [{"label": "미확인", "n": n - len(edu)}]
    tech = [i for i in ids if emp[i]["function"] in TECH_FUNCTIONS]
    tech_adv = sum(1 for i in tech if i in edu and edu[i]["degree"] in ("PhD", "Master"))

    # prior career (before hire, clipped at hire) -> experience at hire; + tenure = total experience
    prior = Counter()
    employers = Counter()
    for r in conn.execute(f"""SELECT c.employee_id, c.start_date, c.end_date, COALESCE(cd.company_name, c.company_code) company
                              FROM career_history c LEFT JOIN career_details cd USING(career_id) WHERE c.employee_id IN ({q})""", ids):
        h = emp[r["employee_id"]]["hire_date"]
        if r["start_date"] < h:
            prior[r["employee_id"]] += _months(r["start_date"], min(r["end_date"] or h, h))
            employers[r["company"]] += 1
    tenure_m = {i: _months(emp[i]["hire_date"], d) for i in ids}
    exp_y = [(prior[i] + tenure_m[i]) / 12 for i in ids]
    ten_y = [tenure_m[i] / 12 for i in ids]
    newgrad = sum(1 for i in ids if prior[i] == 0)

    ages = [_months(emp[i]["birth_date"], d) / 12 for i in ids if emp[i]["birth_date"]]
    age_ok = len(ages) >= k
    one = lambda s, *a: conn.execute(s, a).fetchone()[0]  # noqa: E731
    mean = lambda v: round(statistics.mean(v), 1) if v else None  # noqa: E731
    pct = lambda a, b: round(a / b * 100, 1) if b else None  # noqa: E731
    return {
        "as_of": d, "org_id": org_id, "headcount": n, "min_group_size": k,
        "gender": _gender([emp[i]["gender"] for i in ids], k),
        "degrees": degrees,
        "research_adv": {"n": len(tech), "adv": tech_adv, "pct": pct(tech_adv, len(tech))},
        "age": {"known": len(ages), "unknown": n - len(ages), "avg": mean(ages) if age_ok else None, "suppressed": bool(ages) and not age_ok,
                "bands": _bands(ages, [30, 40, 50], ["30세 미만", "30대", "40대", "50세 이상"]) if age_ok else []},
        "experience": {"avg": mean(exp_y), "bands": _bands(exp_y, [3, 7, 12, 20], ["3년 미만", "3~7년", "7~12년", "12~20년", "20년 이상"])},
        "tenure": {"avg": mean(ten_y), "bands": _bands(ten_y, [1, 2, 3, 5], ["1년 미만", "1~2년", "2~3년", "3~5년", "5년 이상"])},
        "tech": {"tech": len(tech), "non_tech": n - len(tech), "pct": pct(len(tech), n)},
        "entry": {"new": newgrad, "experienced": n - newgrad, "new_pct": pct(newgrad, n)},
        "country": _top(Counter(emp[i]["work_country"] or "미확인" for i in ids)),
        "employment_type": _top(Counter(emp[i]["employment_type"] or "미확인" for i in ids)),
        "schools": _top(Counter(edu[i]["school"] for i in ids if i in edu and edu[i]["school"])),
        "majors": _top(Counter(edu[i]["major"] for i in ids if i in edu and edu[i]["major"])),
        "employers": _top(employers),
        "status": {
            "leaders": one(f"SELECT COUNT(DISTINCT employee_id) FROM org_leadership WHERE employee_id IN ({q}) AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)", *ids, d, d),
            "concurrent": one(f"""SELECT COUNT(DISTINCT employee_id) FROM assignments WHERE assignment_type='CONCURRENT' AND employee_id IN ({q})
                                  AND valid_from <= ? AND (valid_to IS NULL OR ? < valid_to)""", *ids, d, d),
            "on_leave": one(f"""SELECT COUNT(DISTINCT employee_id) FROM leave_records WHERE status IN ('APPROVED','RETURNED') AND employee_id IN ({q})
                                AND start_date <= ? AND ? < COALESCE(actual_return_date, planned_return_date)""", *ids, d, d),
            "research_service": one(f"""SELECT COUNT(DISTINCT employee_id) FROM military_service WHERE employee_id IN ({q})
                                        AND start_date <= ? AND (planned_end_date IS NULL OR ? < planned_end_date)""", *ids, d, d),
        },
        "definitions": {
            "tech": "Tech = 주소속 조직 기능이 Hardware·Software·Deployment·AI Service. 연구직 석·박사 비율의 분모도 Tech 인원",
            "experience": "실무경력 = 입사 전 경력(입사일에서 절단, 중복 기간 미보정) + 현 재직기간. 신입 = 입사 전 경력 기록 없음",
            "degree": "최종학력 = 기준일까지 졸업한 최고 학위. 학력 기록 없음 = 미확인",
            "age": f"생년월일 기록이 있는 인원만. {k}명 미만이면 비공개",
            "top": "출신 대학·전공 = 최종학력 기준, 이전 근무 기업 = 입사 전 경력 건수 (상위 10)",
        },
    }
