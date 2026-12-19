"""Weekly HR Report email (HTML). Reads only the frozen report run (exec dashboard + outlook + weekly block), redacted for the
recipient, so the email and the web report show the same numbers. Plain HTML with inline styles and a small <style> for
phones (cards stack under 600px); bars are HTML tables, no images or scripts. Money in 억/만원 (metrics.won).
"""
from __future__ import annotations

import html

from . import execdash as XD
from . import weekly as WK
from .metrics import won

INK, MUTE, LINE, ACC, WASH, BAD, OK = "#22252A", "#626871", "#E5E7EB", "#FFC928", "#FFF6D6", "#B42318", "#176B4D"
KIND = {"ACTUAL": "실제", "CONFIRMED": "확정", "FORECAST": "예측", "SIMULATION": "가정"}
e = html.escape


def _n(v, d=0):
    return "—" if v is None else f"{v:,.{d}f}"


def _delta(v, money=False):
    if v is None:
        return ""
    if v == 0:
        return f"<span style='color:{MUTE}'>변동 없음</span>"
    c = OK if v > 0 else BAD
    return f"<span style='color:{c}'>{'+' if v > 0 else '−'}{won(abs(v), short=True) if money else _n(abs(v), 0 if float(v).is_integer() else 1)}</span>"


def _card(label, value, sub=""):
    return (f"<td class='kc' style='width:50%;padding:6px;vertical-align:top'><div style='border:1px solid {LINE};border-radius:10px;padding:12px 14px'>"
            f"<div style='font-size:12px;color:{MUTE}'>{e(label)}</div><div style='font-size:22px;font-weight:700;margin:4px 0'>{value}</div>"
            f"<div style='font-size:12px;color:{MUTE}'>{sub}</div></div></td>")


def _cards(items):
    rows = [items[i:i + 2] for i in range(0, len(items), 2)]
    return "".join(f"<tr>{''.join(_card(*c) for c in r)}{'' if len(r) == 2 else '<td></td>'}</tr>" for r in rows)


def _sec(n, title, sub=""):
    return (f"<tr><td style='padding:20px 24px 6px'><div style='font-size:16px;font-weight:700'><span style='display:inline-block;background:{ACC};border-radius:6px;"
            f"padding:0 7px;margin-right:6px'>{n}</span>{e(title)}</div>{f'<div style=\"font-size:12px;color:{MUTE};margin-top:2px\">{sub}</div>' if sub else ''}</td></tr>")


def _table(cols, rows, empty="데이터 없음"):
    if not rows:
        return f"<div style='font-size:13px;color:{MUTE}'>{e(empty)}</div>"
    th = "".join(f"<th style='text-align:{'right' if r else 'left'};font-weight:600;color:{MUTE};padding:6px 8px;border-bottom:1px solid {LINE}'>{e(c)}</th>" for c, r in cols)
    tr = "".join("<tr>" + "".join(f"<td style='padding:6px 8px;border-bottom:1px solid #F1F2F4;text-align:{'right' if c[1] else 'left'}'>{v}</td>" for c, v in zip(cols, r)) + "</tr>" for r in rows)
    return f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='font-size:13px;border-collapse:collapse'><tr>{th}</tr>{tr}</table>"


def _bars(rows, total_key="now"):
    mx = max((r[total_key] for r in rows), default=0) or 1
    out = ""
    for r in rows:
        w = max(2, round(r[total_key] / mx * 100))
        out += (f"<tr><td style='font-size:12px;padding:3px 8px 3px 0;white-space:nowrap;width:1%'>{e(r['unit'])}</td>"
                f"<td style='padding:3px 0'><table role='presentation' width='{w}%' cellpadding='0' cellspacing='0'><tr><td style='background:{INK};height:10px;border-radius:0 4px 4px 0'></td></tr></table></td>"
                f"<td style='font-size:12px;padding:3px 0 3px 8px;text-align:right;white-space:nowrap;width:1%'><b>{r[total_key]}</b> {_delta(r['change'])}</td></tr>")
    return f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0'>{out}</table>"


def summary_lines(p: dict, wk: dict) -> list[str]:
    """Three lines from the frozen numbers (no AI): what changed last week, what is due, what to look at first."""
    k, w = wk["kpi"], wk["week"]
    d = k["headcount"] - k["headcount_prev"]
    moved = [f"{lbl} {k[key]}명" for key, lbl in (("hires", "입사"), ("exits", "퇴사"), ("leave_starts", "휴직 시작"), ("returns", "복직")) if k[key]]
    lines = [f"지난주 재직 인원은 {k['headcount']}명으로 " + ("전주와 같으며" if d == 0 else f"전주보다 {abs(d)}명 {'늘었으며' if d > 0 else '줄었으며'}")
             + (f", {', '.join(moved)}이 있었습니다" if moved else ", 입사·퇴사·휴직·복직은 없었습니다")
             + (f" (데이터는 {w['data_to']}까지)." if w["partial"] else ".")]
    n = wk["next30"]
    due = [f"{lbl} {n[key]}명" for key, lbl in (("hires", "입사"), ("exits", "퇴사"), ("leave_starts", "휴직 시작"), ("returns", "복직"),
                                                ("visa", "비자 만료"), ("service_end", "전문연구요원 등 복무 종료")) if n[key]]
    lines.append(f"앞으로 30일 동안 확정된 일정은 {', '.join(due)}입니다." if due else "앞으로 30일 동안 확정된 인사 일정은 없습니다.")
    ol = p.get("outlook") or {}
    first = next((c for i in ol.get("top", []) for c in ol.get("cards", []) if c["id"] == i), None)
    pr = wk["actions"]["priority"]
    if first:
        lines.append(f"먼저 볼 항목은 '{first['title']}'입니다. " + (first.get("headline") or first["current"])
                     + ("" if pr else " (긴급으로 분류된 항목은 없음)"))
    else:
        lines.append("긴급 또는 주의로 분류된 전망 항목은 없습니다.")
    return lines


def render(conn, run: dict, viewer, link_base: str = "") -> str:
    p = XD.redact(run["payload"], viewer)
    wk = WK.redact(p["weekly"], viewer)
    K, w, ol = p["kpis"], wk["week"], p.get("outlook") or {}
    k = wk["kpi"]
    comp = "monthly_cost_krw" in K
    cards = [("전체 재직 인원", f"{_n(k['headcount'])}<small style='font-size:13px'>명</small>", f"전주 대비 {_delta(k['headcount'] - k['headcount_prev'])}"),
             ("지난주 입사 / 퇴사", f"+{k['hires']} / −{k['exits']}", f"휴직 시작 {k['leave_starts']} · 복직 {k['returns']} · 휴직 중 {k['on_leave']}"),
             (K["attrition_pct"]["label"] if "attrition_pct" in K else "퇴사율", f"{_n(K.get('attrition_pct', {}).get('value'), 1)}%",
              f"조기 퇴사 비중 {_n(K.get('early_exit_pct', {}).get('value'), 1)}% · 최근 12개월 퇴사 {_n(K.get('exits_12m', {}).get('value'))}명"),
             ("진행 중 채용 TO", f"{_n(K['open_to']['value'])}<small style='font-size:13px'>건</small>",
              f"충원율 {_n((p.get('recruiting') or {}).get('fill_rate_pct'), 1)}%" if p.get("recruiting") else "충원율: 게시된 스냅샷 없음")]
    if comp:
        cards += [("월간 총인건비 (추정)", won(K["monthly_cost_krw"]["value"], short=True), "기본연봉 + 목표 PBB ÷ 12 (실지급 아님)"),
                  ("1인당 월 평균 인건비", won(K["per_head_monthly_krw"]["value"]), "같은 기준")]
    org = wk["org"]
    org_t = _bars([r for r in org if r["now"] or r["change"]])
    cost_t = _table([("본부", 0), ("월 인건비", 1), ("전주 대비", 1)], [(e(r["group"]), won(r["monthly_krw"]) if r["monthly_krw"] is not None else "비공개(n<5)",
                                                                   _delta(r["change_krw"], True) if r["change_krw"] is not None else "—") for r in wk.get("org_cost") or []]) if comp else ""
    teams = _table([("팀", 0), ("인원", 1), ("증감", 1)], [(e(t["team"]), t["now"], _delta(t["change"])) for t in wk["teams"]], "지난주 팀별 인원 변동 없음")
    trans = _table([("구분", 0), ("from", 0), ("to", 0), ("건수", 1)], [(e(t["type"]), e(t["from"]), e(t["to"]), t["n"]) for t in wk["transfers"]], "지난주 인사이동 없음")
    n = wk["next30"]
    nx = _table([("항목", 0), ("건수", 1), ("구분", 0)], [("입사 예정", n["hires"], "확정"), ("퇴사 예정", n["exits"], "확정"), ("휴직 시작", n["leave_starts"], "확정"),
                                                      ("복직", n["returns"], "확정"), ("비자 만료", n["visa"], "확정"), ("전문연구요원 등 복무 만료", n["service_end"], "확정"),
                                                      ("계약 만료", "—", e(n["contract_note"]))])
    sched = "".join(f"<li>{e(s)}</li>" for s in n["schedule"]) or "<li>30일 안에 등록된 평가·보상 일정 없음</li>"
    # 5. AI 전망 (frozen with the run; rule text when the AI was off or failed)
    ai = wk.get("ai") or {}
    seen = {c["id"] for c in ol.get("cards", [])}            # recipient's rights: drop items of cards they may not see
    pick = [x for x in ai.get("items") or [] if x["id"] in seen]
    ai_html = "".join(f"<li style='margin:8px 0'><b>{e(x['title'])}</b>{(' · ' + e(x['level'])) if x.get('level') else ''}<br><b style='font-weight:600'>{e(x['text'])}</b>"
                      + (f"<br><span>{e(x['detail'])}</span>" if x.get("detail") else "")
                      + (f"<br><span style='color:{MUTE}'>검토 사항: {e(' / '.join(x['actions']))}</span>" if x.get("actions") else "")
                      + (f" <span style='color:{BAD}'>[수치 확인 필요: {e(', '.join(x['unverified']))}]</span>" if x.get("unverified") else "") + "</li>" for x in pick)
    ai_head = (f"AI 생성 · 검토 필요 · {e(ai.get('model', ''))} · 집계값만 전송" if ai.get("source") == "AI"
               else f"규칙 기반 요약 (AI 아님){' · AI 호출 실패: ' + e(ai['error']) if ai.get('error') else ''}")
    # 6. Action items
    A = wk["actions"]
    act = "".join(f"<li style='margin:5px 0'><b>{e(x['title'])}</b> — {e(x.get('headline') or x['when'])}<br><span style='color:{MUTE}'>검토 사항:</span> {e(x['action'])}</li>"
                  for x in A["priority"]) or "<li>긴급으로 분류된 항목 없음</li>"
    lo, ha, pe = A["long_open_to"], A["hr_actions"], A["pending"]
    misc = (f"<li>장기 미충원 포지션 {lo['n']}건{(' (가장 오래된 승인일 ' + e(lo['oldest']) + ')') if lo['oldest'] else ''} · 기준: {e(lo['rule'])}</li>"
            f"<li>대응 과제 진행 중 {ha['open']}건 · 기한 경과 {ha['overdue']}건 · 7일 내 기한 {ha['due_7d']}건</li>"
            f"<li>미처리 승인: 인사 변경 {pe['hr_change_requests']}건 · 증명서 {pe['certificate_requests']}건</li>")
    dec = "".join(f"<li><b>{e(x['title'])}</b> — {e(x['need'])}</li>" for x in A["decisions"]) or "<li>없음</li>"
    month = ""
    if wk.get("monthly"):
        M = wk["monthly"]
        comp_rows = M.get("cost_by_exp")
        month = (_sec("+", "월간 심층 (매월 첫째 월요일)", "경력연차별 인건비 · 조직별 보상 편차 · 인력 구성 추이 · 예측 대비 실적")
                 + "<tr><td style='padding:4px 24px'>"
                 + ("<div style='font-size:13px;font-weight:600;margin:8px 0 4px'>경력연차별 인건비 (추정)</div>"
                    + _table([("경력", 0), ("인원", 1), ("월 인건비", 1)], [(e(r["band"]), r["n"], won(r["monthly_krw"]) if r["monthly_krw"] is not None else "비공개") for r in comp_rows]) if comp_rows else "")
                 + ("<div style='font-size:13px;font-weight:600;margin:12px 0 4px'>조직별(기능·직책) 보상 편차 · 연봉 역전</div>"
                    + _table([("집단", 0), ("인원", 1), ("역전 쌍", 1), ("최대 편차 %", 1)], [(e(r["group"]), e(str(r["n"])), _n(r["pairs"]), _n(r["spread"], 1)) for r in M.get("pay_equity") or [] if r["pairs"] is not None])
                    + f"<div style='font-size:11.5px;color:{MUTE}'>5명 미만 집단 {sum(r['pairs'] is None for r in M['pay_equity'])}개는 비공개</div>" if M.get("pay_equity") else "")
                 + "<div style='font-size:13px;font-weight:600;margin:12px 0 4px'>인력 구성 추이 (12개월 변화 %p)</div>"
                 + _table([("구분", 0), ("항목", 0), ("현재 %", 1), ("12개월 변화", 1)], [(e(r["dim"]), e(r["cat"]), _n(r["now"], 1), _n(r["chg"], 1)) for r in M.get("composition") or []])
                 + "<div style='font-size:13px;font-weight:600;margin:12px 0 4px'>예측 대비 실적</div>"
                 + (_table([("예측일", 0), ("범위", 0), ("목표일", 0), ("예측", 1), ("실제", 1), ("오차", 1)],
                           [(e(r["as_of"]), e(r["scope"]), e(r["target_date"]), _n(r["forecast"], 1), _n(r["actual"]), _n(r["error"], 1)) for r in (M.get("validation") or {}).get("rows", []) if r["method"] == "TREND"][:12])
                    if (M.get("validation") or {}).get("rows") else f"<div style='font-size:13px;color:{MUTE}'>목표일이 지난 예측 없음 · 다음 검증 가능일 {e(str((M.get('validation') or {}).get('next_due') or '—'))}</div>")
                 + "</td></tr>")
    link = f"{link_base}report.html?run={run['run_id']}"
    summ = "".join(f"<li style='margin:4px 0'>{e(x)}</li>" for x in summary_lines(p, wk))
    period = f"{w['start']} (월) ~ {w['end']} (일)" + (f" · 데이터 기준일 {w['data_to']}" if w["partial"] else "")
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(wk['subject'])}</title>
<style>@media (max-width:600px){{.wrap{{width:100%!important}} .kc{{display:block!important;width:100%!important;box-sizing:border-box}} .pad{{padding-left:14px!important;padding-right:14px!important}}}}</style></head>
<body style="margin:0;background:#F7F8FA;font-family:Pretendard,'Malgun Gothic','Apple SD Gothic Neo',sans-serif;color:{INK}">
<div style="display:none;max-height:0;overflow:hidden">{e(summary_lines(p, wk)[0])}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:16px 8px">
<table role="presentation" class="wrap" width="640" cellpadding="0" cellspacing="0" style="background:#fff;border:1px solid {LINE};border-radius:12px;overflow:hidden">
<tr><td style="background:{INK};color:#fff;padding:18px 24px" class="pad"><div style="font-size:12px;color:{ACC};font-weight:700">NEXORA HRIS · Weekly HR Report · 100% 합성 데이터</div>
<div style="font-size:19px;font-weight:700;margin-top:6px">{w['year']}년 {w['month']}월 {w['nth']}주차 인력 현황 및 주요 검토 사항</div><div style="font-size:12px;color:#C9CDD3;margin-top:4px">집계 기간 {e(period)} · 스냅샷 {e(run['run_id'])}</div></td></tr>
{_sec(1, "Executive Summary", "지난주 변화와 특이사항 (규칙 기반 3줄)")}
<tr><td class="pad" style="padding:0 24px"><ul style="margin:0;padding-left:18px;font-size:14px;background:{WASH};border-radius:10px;padding:10px 10px 10px 28px">{summ}</ul></td></tr>
{_sec(2, "주요 인력 KPI", "웹 Executive Report와 같은 스냅샷")}
<tr><td class="pad" style="padding:0 18px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{_cards(cards)}</table></td></tr>
{_sec(3, "조직별 인력 변동", "본부 인원 (막대) · 전주 대비 증감")}
<tr><td class="pad" style="padding:0 24px">{org_t}{('<div style="font-size:13px;font-weight:600;margin:12px 0 4px">본부별 월 인건비 (추정)</div>' + cost_t) if comp else ''}
<div style="font-size:13px;font-weight:600;margin:12px 0 4px">팀별 인원 증감</div>{teams}<div style="font-size:13px;font-weight:600;margin:12px 0 4px">주요 인사이동 (건수)</div>{trans}</td></tr>
{_sec(4, "향후 30일 예정 사항", f"{e(n['from'])} ~ {e(n['to'])} · 승인·확정된 일정만")}
<tr><td class="pad" style="padding:0 24px">{nx}<div style="font-size:13px;font-weight:600;margin:12px 0 4px">평가·보상 일정</div><ul style="margin:0;padding-left:18px;font-size:13px">{sched}</ul></td></tr>
{_sec(5, "AI 기반 인력 전망", ai_head)}
<tr><td class="pad" style="padding:0 24px"><ul style="margin:0;padding-left:18px;font-size:13px">{ai_html or '<li>표시할 항목 없음</li>'}</ul>
<div style="font-size:11.5px;color:{MUTE};margin-top:6px">전망은 과거 흐름 지속 가정이며 인과·유의성 판단이 아님 · 개인별 예측 없음 · 예산 데이터가 없어 예산 초과 여부는 판단하지 않음</div></td></tr>
{_sec(6, "HR Action Items")}
<tr><td class="pad" style="padding:0 24px;font-size:13px"><div style="font-weight:600;margin:4px 0">금주 우선 검토</div><ul style="margin:0;padding-left:18px">{act}</ul>
<div style="font-weight:600;margin:10px 0 4px">미충원 · 기한 · 미처리</div><ul style="margin:0;padding-left:18px">{misc}</ul>
<div style="font-weight:600;margin:10px 0 4px">경영진 의사결정 필요</div><ul style="margin:0;padding-left:18px">{dec}</ul></td></tr>
{month}
{_sec(7, "HRIS 상세 대시보드")}
<tr><td class="pad" style="padding:4px 24px 8px"><a href="{e(link)}" style="display:inline-block;background:{ACC};color:{INK};text-decoration:none;font-weight:700;padding:11px 18px;border-radius:8px">웹 보고서 열기</a>
<a href="{e(link_base)}outlook.html" style="display:inline-block;color:{INK};padding:11px 12px;font-size:13px">전망·대응 전체 →</a></td></tr>
<tr><td class="pad" style="padding:12px 24px 20px;font-size:11.5px;color:{MUTE};border-top:1px solid {LINE}">{' · '.join(e(x) for x in p['notes'])}. 개인 이름·사번·개인 급여는 메일에 넣지 않습니다.
{'' if comp else ' 이 메일은 수신자 권한에 따라 인건비 항목을 뺀 판입니다.'}</td></tr>
</table></td></tr></table></body></html>"""
