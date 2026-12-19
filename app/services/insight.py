"""People Analytics insight (인사이트): numbers the system already computed (headcount pace, attrition, yearly pay tracking)
are turned into a short brief.

- Rule-based brief: always available, deterministic, not labelled AI.
- AI brief (optional): only when GEMINI_API_KEY is set on the server (Google Gemini, model $GEMINI_MODEL). It gets the same aggregate facts as JSON
  (no names, no employee ids, groups under K already suppressed by the source services) and writes an interpretation.
  It must not invent numbers, claim causes or significance, or recommend actions about individuals. The output is shown
  labelled 'AI 생성 · 검토 필요'. Each call is audit-logged with the hash of the facts that were sent (read-only showcase: to the
  server log instead of the DB, and at most $HRIS_AI_DAILY_LIMIT calls per server instance per day). Nothing is stored in the browser.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid

from ..auth import Principal
from ..db import now_utc, transaction
from . import comptrack as CT
from . import scenarios as SC
from . import exits as EX
from . import hcpace as HP
from . import people as PE
from .audit import audit
from .outlook import WRITING

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")


def facts(conn, user: Principal) -> dict:
    d = PE.business_date(conn)
    year = int(d[:4]) + (1 if d[5:7] == "12" else 0)
    hp = HP.build(conn, user, year, d)
    t = hp["total"]
    a = EX.attrition(conn, d, k=5, early_months=12)
    out = {"as_of": d, "data": "100% 합성 데이터 (가상 회사)",
           "headcount": {"now": t["headcount"], "target_year": year, "target": t["target"], "months_left": t["months_left"],
                         "forecast_by_method": {m["label"]: {"year_end": m["proj"], "past_error_mae": m["mae"]} for m in t["methods"].values()},
                         "scenario_open_to": t["bridge"], "need_monthly": t.get("need_monthly"), "best_past_monthly_net": t["best_run"]["max_monthly"],
                         "compare": hp["compare"]},
           "attrition": {"by_year": a["by_year"], "early_exit": {"definition": "입사 후 12개월 미만 퇴사", "definition_months": 12, **a["early"]}, "official_reasons_top": a["official_reasons"][:5],
                         "by_group_12m": [g for g in a["by_group_12m"] if not g["suppressed"]]}}
    if user.can("analytics.comp"):
        ct = CT.build(conn, d)
        out["pay"] = [{"year": y["year"], "partial": y["partial"], "labour_cost_change_pct": (y.get("cost") or {}).get("change_pct"),
                       "stayers_base_change_pct": (y.get("cost") or {}).get("stay_base_pct"),
                       "actual_avg_raise_pct": (y.get("actual") or {}).get("avg_pct"),
                       "raise_by_grade": {g["grade"]: g["avg_pct"] for g in (y.get("actual") or {}).get("by_grade", []) if g["avg_pct"] is not None},
                       "plan": [{"base_by_position": p["position"], "grade_addon_pp": p["grade_bonus"]} for p in y["plans"]]}
                      for y in ct["years"] if not y["future"]][-3:]
    out["scenarios_12m"] = SC.facts(conn, d, user.can("analytics.comp"))   # rate-based paths; cost at current pay, no raise assumed
    text = json.dumps(out, ensure_ascii=False)
    if re.search(r"NX\d{4}", text):          # never send an employee id
        raise RuntimeError("insight facts contain an employee id")
    return out


def rules(f: dict) -> list[dict]:
    """Plain comparisons of the facts, worded neutrally. Each item says which number it reads."""
    out = []
    h = f["headcount"]
    fc = h["forecast_by_method"]
    lo, hi = min(v["year_end"] for v in fc.values()), max(v["year_end"] for v in fc.values())
    out.append({"title": "인원 전망", "detail": f"과거 흐름이 그대로 이어지면 {h['target_year']}년 말 재직 인원은 현재 {h['now']}명에서 약 {lo:.0f}~{hi:.0f}명이 될 것으로 예상됩니다."
                + (f" {h['target_year']}년 인원 목표는 {h['target']}명입니다." if h["target"] else " 인원 목표가 아직 입력되지 않아 충분한지는 판단하지 않았습니다."),
                "basis": "인원 목표 화면의 두 방식(최근 12개월 평균, 과거 같은 달 평균) 전망 · 통계적 예측"})
    if h["target"] and h.get("need_monthly") is not None and h["best_past_monthly_net"] is not None and h["need_monthly"] > h["best_past_monthly_net"]:
        out.append({"title": "목표 달성 속도", "detail": f"목표를 맞추려면 매달 평균 {h['need_monthly']:.1f}명씩 인원이 늘어야 하지만, 과거 같은 길이의 기간 중 가장 빨리 늘었던 때도 월평균 {h['best_past_monthly_net']:.1f}명이었습니다.",
                    "basis": "필요 순증 vs 과거 최고"})
    c = h["compare"]
    out.append({"title": "입·퇴사 비교", "detail": f"{c['label'].split(' vs')[0].split(' (')[0]} 동안 {c['current']['hires']}명이 입사하고 {c['current']['exits']}명이 퇴사했습니다. "
                f"{'그 전 12개월' if c['label'].startswith('최근 12개월') else '전년 같은 기간'}에는 입사 {c['previous']['hires']}명, 퇴사 {c['previous']['exits']}명이었습니다.",
                "basis": f"비교 기간: {c['label']} · 실제 · 원인 판정 아님"})
    yrs = [y for y in f["attrition"]["by_year"] if y["rate_pct"] is not None and not y["partial"]]
    if len(yrs) >= 2:
        a, b = yrs[-2], yrs[-1]
        out.append({"title": "연간 퇴사율", "detail": f"{b['year']}년 퇴사율은 {b['rate_pct']}%로, 전년({a['rate_pct']}%)보다 "
                    + (f"{abs(round(b['rate_pct'] - a['rate_pct'], 1))}%p {'높습니다' if b['rate_pct'] > a['rate_pct'] else '낮습니다'}." if b["rate_pct"] != a["rate_pct"] else "같습니다."),
                    "basis": "연간 퇴사 ÷ 그해 평균 재직 인원 · 실제"})
    e = f["attrition"]["early_exit"]
    if e["share_of_exits_pct"] is not None:
        out.append({"title": "조기 퇴사", "detail": f"지금까지 퇴사한 사람 중 {e['share_of_exits_pct']}%가 입사 1년 안에 퇴사했습니다. 입사자 전체를 기준으로 보면 {e['cohort_rate_pct']}%가 1년 안에 퇴사했습니다.",
                    "basis": "조기 퇴사 = 입사 후 12개월 미만 퇴사 · 앞의 비율은 퇴사자, 뒤의 비율은 입사자가 분모 · 실제"})
    for y in (f.get("pay") or [])[-1:]:
        g = y["raise_by_grade"]
        if len(g) >= 2:
            out.append({"title": f"{y['year']}년 인상률", "detail": f"{y['year']}년 평균 연봉 인상률은 {y['actual_avg_raise_pct']}%였고, 평가 등급별로는 " + ", ".join(f"{k} {v}%" for k, v in g.items())
                        + f"였습니다. 같은 해 연봉 기준 월 인건비는 입사·퇴사를 포함해 {y['labour_cost_change_pct']}% 달라졌습니다.", "basis": "평가와 명시 연결된 변경만 등급별 집계 · 실제"})
    return out


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _known_numbers(f: dict) -> set[str]:
    out = set()
    for t in _NUM.findall(json.dumps(f, ensure_ascii=False)):
        v = float(t.replace(",", ""))
        out |= {f"{v:g}", f"{round(v):g}", f"{round(v, 1):g}", f"{abs(v):g}"}
    return out


def unverified(text: str, known: set[str]) -> list[str]:
    """Numbers in an AI sentence that do not appear in the facts (years and counts up to 12 are allowed)."""
    bad = []
    for t in _NUM.findall(text):
        v = float(t.replace(",", ""))
        if f"{v:g}" in known or f"{round(v, 1):g}" in known or v <= 12 or (2000 <= v <= 2100 and v == int(v)):
            continue
        bad.append(t)
    return bad


def _key() -> str | None:
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


def ai_available() -> bool:
    return bool(_key())


_CALLS = {"day": None, "n": 0}     # per server instance; a guard against a public page draining the key, not an exact quota


def _take_call() -> None:
    day, cap = now_utc()[:10], int(os.environ.get("HRIS_AI_DAILY_LIMIT", "50"))
    if _CALLS["day"] != day:
        _CALLS.update(day=day, n=0)
    if _CALLS["n"] >= cap:
        raise ValueError(f"오늘 AI 해석 사용 한도({cap}회)에 도달했습니다. 내일 다시 시도하세요")
    _CALLS["n"] += 1


def _strict(s):
    """JSON schema for Gemini: same shape, without additionalProperties (the server checks the keys it reads)."""
    if isinstance(s, dict):
        return {k: _strict(v) for k, v in s.items() if k != "additionalProperties"}
    return [_strict(x) for x in s] if isinstance(s, list) else s


SYSTEM = """당신은 인사팀을 돕는 People Analytics 분석가입니다. 사용자는 인사 담당자이며, 아래 JSON은 HRIS가 이미 계산한 집계 수치입니다(100% 합성 데이터).
규칙:
- JSON에 있는 숫자만 인용하세요. 새 숫자를 만들거나 추정치를 계산해 내지 마세요. 계산이 필요하면 어떤 두 숫자를 비교했는지 밝히세요.
- 인과관계나 통계적 유의성을 주장하지 마세요. '~때문'이 아니라 '~와 함께 나타남', '확인해 볼 만함'으로 쓰세요.
- 전망은 과거 흐름이 이어진다는 가정임을 밝히세요.
- 특정 개인에 대한 판단·조치를 제안하지 마세요. 집단·제도 수준에서 확인할 질문을 제안하세요.
- 인사팀장이 CHRO에게 보고하는 자연스러운 한국어 문장으로 쓰세요.

""" + WRITING

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["headline", "insights", "check_next", "caveats"],
          "properties": {
              "headline": {"type": "string"},
              "insights": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["title", "detail", "numbers_used"],
                                                      "properties": {"title": {"type": "string"}, "detail": {"type": "string"},
                                                                     "numbers_used": {"type": "array", "items": {"type": "string"}}}}},
              "check_next": {"type": "array", "items": {"type": "string"}},
              "caveats": {"type": "array", "items": {"type": "string"}}}}


def gemini(system: str, prompt: str, schema: dict, check) -> tuple[dict, str, dict]:
    """One Gemini call with a JSON schema. check(out) must hold for the answer to be used. Returns (out, model, usage)."""
    if not ai_available():
        raise PermissionError("AI 해석은 서버에 API 키가 설정된 경우에만 사용할 수 있습니다")
    from google import genai
    from google.genai import types
    _take_call()
    client = genai.Client(api_key=_key())
    r = client.models.generate_content(model=MODEL, contents=prompt, config=types.GenerateContentConfig(
        system_instruction=system, response_mime_type="application/json", response_json_schema=_strict(schema), max_output_tokens=8000))
    cand = (r.candidates or [None])[0]
    why = getattr(cand, "finish_reason", None)
    why = getattr(why, "name", why)
    if cand is None or why in ("SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION", "OTHER"):
        raise ValueError("AI가 이 요청에 답하지 않았습니다")
    if why == "MAX_TOKENS":
        raise ValueError("AI 응답이 길이 제한에 걸렸습니다. 질문을 줄여 다시 시도하세요")
    try:
        out = json.loads(r.text)
        assert check(out)
    except Exception:
        raise ValueError("AI 응답 형식이 올바르지 않습니다. 다시 시도하세요")
    u = r.usage_metadata
    return out, r.model_version or MODEL, {"input_tokens": getattr(u, "prompt_token_count", None), "output_tokens": getattr(u, "candidates_token_count", None)}


def record(conn, user: Principal, action: str, rec: dict) -> None:
    """Audit an AI call (read-only showcase: the server log, the DB is not a system of record)."""
    from .. import readonly as RO
    if RO.READONLY:
        print(action, user.user_id, json.dumps(rec, ensure_ascii=False), flush=True)
    else:
        with transaction(conn):
            audit(conn, user.user_id, action, "insight", uuid.uuid4().hex[:12], None, rec, correlation_id=uuid.uuid4().hex)


def ai_brief(conn, user: Principal, question: str | None = None) -> dict:
    if not ai_available():
        raise PermissionError("AI 해석은 서버에 API 키가 설정된 경우에만 사용할 수 있습니다")
    f = facts(conn, user)
    q = (question or "").strip()[:500]
    if re.search(r"NX\d{4}", q):
        raise ValueError("질문에 사번을 넣지 마세요 (집계 수치만 해석합니다)")
    prompt = f"<facts>\n{json.dumps(f, ensure_ascii=False)}\n</facts>\n\n" + (f"질문: {q}" if q else "이 수치로 이번 분기 인사팀이 볼 만한 점을 정리해 주세요.")
    out, model, usage = gemini(SYSTEM, prompt, SCHEMA, lambda o: isinstance(o.get("insights"), list) and isinstance(o.get("headline"), str))
    out.setdefault("check_next", []); out.setdefault("caveats", [])
    for x in out["insights"]:
        x.setdefault("numbers_used", []); x.setdefault("detail", ""); x.setdefault("title", "")
    known = _known_numbers(f)
    for x in out["insights"]:               # server-side check: every number should come from the facts
        x["unverified_numbers"] = unverified(x["detail"] + " " + " ".join(x["numbers_used"]), known)
    out["unverified_count"] = sum(len(x["unverified_numbers"]) for x in out["insights"])
    record(conn, user, "AI_INSIGHT", {"model": model, "question": q or None,
                                      "facts_sha256": hashlib.sha256(json.dumps(f, ensure_ascii=False, sort_keys=True).encode()).hexdigest(), **usage})
    return {**out, "model": model, "generated_at": now_utc(), "as_of": f["as_of"]}


def brief(conn, user: Principal) -> dict:
    f = facts(conn, user)
    return {"as_of": f["as_of"], "rules": rules(f), "ai_available": ai_available(), "facts": f,
            "note": "규칙 기반 요약은 화면의 집계 수치를 비교한 것입니다. 원인 판정이 아니며 100% 합성 데이터입니다."}
