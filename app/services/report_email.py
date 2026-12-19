"""Weekly Executive Report email (Phase 9, ANALYTICS_REPORT_DESIGN.md §8). Preview, recipients, schedule and a send log — no real sending.

- The body is rendered from a frozen report run (same numbers as the web report), aggregates only, plus a login-required link.
- Each recipient gets the view their permissions allow: a user without comp analytics, or an address without a user, gets no pay figures.
- Sending goes through a Sender interface; only DryRunSender exists (writes DRY_RUN log rows). The transport is decided later and runs
  from a company server/cron, never from the read-only showcase. UNIQUE(run_id, recipient_id) stops a second send of the same run.
"""
from __future__ import annotations

import html
import re

from ..auth import Principal, ROLE_ACTIONS
from ..db import now_utc
from . import execdash as XD
from .metrics import won  # noqa: F401  (shared KRW format, also used here)

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"]


class DryRunSender:
    name = "DRY_RUN"

    def send(self, run: dict, recipient: dict, body: str) -> tuple[str, str | None]:
        return "DRY_RUN", None


def _viewer(conn, rec: dict | None) -> Principal:
    """The permissions the email is rendered with: the recipient user's roles, or none (no comp) for a bare address."""
    if rec and rec.get("user_id"):
        roles = [(r["role"], r["scope"]) for r in conn.execute("SELECT role, scope FROM role_assignments WHERE user_id = ? AND (valid_to IS NULL OR valid_to > date('now'))", (rec["user_id"],))]
        return Principal(rec["user_id"], "", "", None, roles)
    return Principal("-", "", "", None, [])


def _f(v, d=0):
    if v is None:
        return "—"
    return f"{v:,.{d}f}"


def render(conn, run: dict, rec: dict | None = None, link_base: str = "") -> str:
    if run["payload"].get("weekly"):
        from .email_weekly import render as render_weekly
        return render_weekly(conn, run, _viewer(conn, rec), link_base)
    p = XD.redact(run["payload"], _viewer(conn, rec))
    k, w = p["kpis"], p.get("wow") or {}
    e = html.escape

    def wow(key, money=False):
        if key not in w:
            return ""
        d = w[key]
        return f" <span style='color:#626871'>(전주 대비 {'+' if d > 0 else ''}{won(d, short=True) if money else _f(d, 0 if float(d).is_integer() else 1)})</span>"
    rows = [("재직 인원", f"{_f(k['headcount']['value'])}명", wow("headcount")),
            ("최근 12개월 입사 / 퇴사", f"+{_f(k.get('hires_12m', {}).get('value'))} / −{_f(k.get('exits_12m', {}).get('value'))}", wow("exits_12m"))]
    if "attrition_pct" in k:
        rows.append((k["attrition_pct"]["label"], f"{_f(k['attrition_pct']['value'], 1)}%", ""))
    if "monthly_cost_krw" in k:
        rows.append(("월간 총인건비 (추정)", won(k['monthly_cost_krw']['value'], short=True), wow("monthly_cost_krw", True)))
        rows.append(("1인당 월 인건비 (추정)", won(k['per_head_monthly_krw']['value']), ""))
    rows.append(("진행 중 TO", f"{_f(k['open_to']['value'])}건", wow("open_to")))
    td = "padding:6px 10px;border-bottom:1px solid #E5E7EB"
    kpi = "".join(f"<tr><td style='{td};color:#626871'>{e(a)}</td><td style='{td};text-align:right;font-weight:700'>{e(b)}{c}</td></tr>" for a, b, c in rows)
    risks = "".join(f"<li style='margin:4px 0'><b>{e(r['title'])}</b> — {e(r['detail'])} <span style='color:#626871'>(기준: {e(r['rule'])})</span></li>" for r in p["risks"][:6])
    rules = "".join(f"<li style='margin:4px 0'><b>{e(r['title'])}</b> {e(r['detail'])}</li>" for r in p["rules"][:5])
    ol = p.get("outlook") or {}
    sec = {"PRIORITY": "우선 검토", "PREPARE": "사전 준비", "LONG_TERM": "중장기 전망"}
    top = [c for i in ol.get("top", []) for c in ol.get("cards", []) if c["id"] == i]
    outlook = "".join(f"<li style='margin:6px 0'><b>{e(c['title'])}</b> <span style='color:#626871'>[{sec[c['section']]}]</span><br>"
                      + (e(c["headline"]) if c.get("headline") else f"{e(c['current'])} · {e(c['change'])} · 시점: {e(c['when'])}")
                      + f"<br><span style='color:#626871'>검토 사항:</span> {e((c.get('checks') or [c['action']])[0])}</li>" for c in top)
    link = f"{link_base}report.html?run={run['run_id']}"
    prev = f"전주 대비 = 직전 스냅샷 {e(p['previous']['as_of'])}와의 차이" if p.get("previous") else "첫 보고서라 전주 비교 없음"
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>Executive Report {e(run['as_of'])}</title></head>
<body style="margin:0;background:#F7F8FA;font-family:Pretendard,'Malgun Gothic',sans-serif;color:#22252A">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="background:#fff;border:1px solid #E5E7EB;border-radius:12px">
<tr><td style="padding:20px 24px 8px"><div style="font-size:12px;color:#626871">NEXORA HRIS · 주간 Executive Report · 100% 합성 데이터</div>
<h1 style="font-size:20px;margin:6px 0 4px">기준일 {e(run['as_of'])} 인사 현황</h1>
<div style="font-size:12px;color:#626871">스냅샷 {e(run['run_id'])} · {prev}</div></td></tr>
<tr><td style="padding:8px 24px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:14px">{kpi}</table></td></tr>
<tr><td style="padding:8px 24px"><h2 style="font-size:15px;margin:8px 0">검토 사항 (기준에 해당하는 사실만)</h2><ul style="padding-left:18px;font-size:13px;margin:0">{risks or '<li>없음</li>'}</ul></td></tr>
<tr><td style="padding:8px 24px"><h2 style="font-size:15px;margin:8px 0">인사 전망 · 사전 대응 (상위 항목, 규칙 기반)</h2><ul style="padding-left:18px;font-size:13px;margin:0">{outlook or '<li>없음</li>'}</ul></td></tr>
<tr><td style="padding:8px 24px"><h2 style="font-size:15px;margin:8px 0">요약 (규칙 기반, AI 아님)</h2><ul style="padding-left:18px;font-size:13px;margin:0">{rules}</ul></td></tr>
<tr><td style="padding:16px 24px"><a href="{e(link)}" style="display:inline-block;background:#FFC928;color:#22252A;text-decoration:none;font-weight:700;padding:10px 16px;border-radius:8px">웹 보고서 열기 (로그인 필요)</a></td></tr>
<tr><td style="padding:8px 24px 20px;font-size:11.5px;color:#626871">{' · '.join(e(n) for n in p['notes'])}. 개인 이름·급여는 메일에 넣지 않습니다.</td></tr>
</table></td></tr></table></body></html>"""


def recipients(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("""SELECT r.recipient_id, r.user_id, u.display_name, r.email, r.active, r.valid_from, r.valid_to, r.created_at
                                             FROM email_recipients r LEFT JOIN users u USING(user_id) WHERE r.kind='EXEC_WEEKLY' ORDER BY r.active DESC, r.recipient_id""")]


def eligible_users(conn) -> list[dict]:
    roles = [r for r, a in ROLE_ACTIONS.items() if "analytics" in a]
    q = ",".join("?" * len(roles))
    return [dict(r) for r in conn.execute(f"""SELECT DISTINCT u.user_id, u.display_name FROM users u JOIN role_assignments ra USING(user_id)
                                              WHERE u.is_active = 1 AND ra.role IN ({q}) ORDER BY u.display_name""", roles)]


def add_recipient(conn, user: Principal, body: dict, today: str) -> dict:
    uid, email = (body.get("user_id") or None), (body.get("email") or "").strip() or None
    if not uid and not email:
        raise ValueError("사용자 또는 이메일 주소가 필요합니다")
    if email and not EMAIL.match(email):
        raise ValueError("이메일 주소 형식이 올바르지 않습니다")
    if uid and uid not in {u["user_id"] for u in eligible_users(conn)}:
        raise ValueError("People Analytics 권한이 있는 사용자만 수신자로 지정할 수 있습니다")
    cur = conn.execute("INSERT INTO email_recipients(user_id, email, kind, active, valid_from, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
                       (uid, email, "EXEC_WEEKLY", 1, today, user.user_id, now_utc()))
    return {"recipient_id": cur.lastrowid}


def deactivate(conn, rid: int, today: str) -> None:
    if not conn.execute("UPDATE email_recipients SET active = 0, valid_to = ? WHERE recipient_id = ? AND active = 1", (today, rid)).rowcount:
        raise ValueError("활성 수신자가 아닙니다")


def schedule(conn) -> dict | None:
    r = conn.execute("SELECT * FROM email_schedules WHERE kind='EXEC_WEEKLY'").fetchone()
    return dict(r) if r else None


def set_schedule(conn, user: Principal, body: dict) -> dict:
    wd, hhmm, tz, en = int(body.get("weekday", -1)), str(body.get("hhmm", "")), str(body.get("tz") or "Asia/Seoul"), 1 if body.get("enabled") else 0
    if not 0 <= wd <= 6 or not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", hhmm):
        raise ValueError("요일(0=월~6=일)과 시각(HH:MM)을 확인하세요")
    conn.execute("""INSERT INTO email_schedules(kind, weekday, hhmm, tz, enabled, updated_by, updated_at) VALUES ('EXEC_WEEKLY',?,?,?,?,?,?)
                    ON CONFLICT(kind) DO UPDATE SET weekday=excluded.weekday, hhmm=excluded.hhmm, tz=excluded.tz, enabled=excluded.enabled,
                    updated_by=excluded.updated_by, updated_at=excluded.updated_at""", (wd, hhmm, tz, en, user.user_id, now_utc()))
    return schedule(conn)


def send(conn, user: Principal, run: dict, dry_run: bool = True, link_base: str = "") -> dict:
    if not dry_run:
        raise ValueError("실제 발송 수단이 설정되지 않았습니다 (발송 방식은 추후 결정). 지금은 dry-run 기록만 가능합니다")
    sender = DryRunSender()
    done, skipped = [], []
    for rec in [r for r in recipients(conn) if r["active"]]:
        if conn.execute("SELECT 1 FROM email_send_log WHERE run_id = ? AND recipient_id = ?", (run["run_id"], rec["recipient_id"])).fetchone():
            skipped.append(rec["recipient_id"])
            continue
        status, err = sender.send(run, rec, render(conn, run, rec, link_base))
        conn.execute("INSERT INTO email_send_log(run_id, recipient_id, status, error, sent_by, sent_at) VALUES (?,?,?,?,?,?)",
                     (run["run_id"], rec["recipient_id"], status, err, user.user_id, now_utc()))
        done.append(rec["recipient_id"])
    return {"sender": sender.name, "logged": len(done), "skipped_already_logged": len(skipped)}


def log(conn, run_id: str) -> list[dict]:
    return [dict(r) for r in conn.execute("""SELECT l.log_id, l.recipient_id, COALESCE(u.display_name, r.email) recipient, l.status, l.error, l.sent_at
                                             FROM email_send_log l JOIN email_recipients r USING(recipient_id) LEFT JOIN users u ON u.user_id = r.user_id
                                             WHERE l.run_id = ? ORDER BY l.log_id""", (run_id,))]
