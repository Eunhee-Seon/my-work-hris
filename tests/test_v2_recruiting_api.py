"""Lightweight recruiting (V2_PRODUCT_SPEC §10) through the HTTP API (fresh DB; tests run in file order)."""
import pytest
from fastapi.testclient import TestClient

from app import db as dbm
from app.cli import build

PW = "nexora-demo"
H = {"X-Requested-With": "nexora"}
S = {}
TODAY = "2026-12-12"


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    p = tmp_path_factory.mktemp("rc") / "hris.db"
    build(p, reset=True)
    mp = pytest.MonkeyPatch()
    mp.setenv("HRIS_DB", str(p))
    from app.main import app
    clients = {}
    for login in ("hradmin", "hrops", "comphr", "recruiter", "manager", "employee"):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"login": login, "password": PW}).status_code == 200
        clients[login] = c
    S["mp"] = mp
    yield clients, dbm.connect(p)
    mp.undo()


def ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def err(r, code=422):
    assert r.status_code == code, r.text
    return r.json()["detail"]


TO = {"org_id": "HWV", "job_title": "Verification Engineer", "work_country": "KR", "req_type": "NEW", "requested_count": "3", "approved_count": "2",
      "request_date": "2026-12-01", "target_start_date": "2027-04-01", "budget_base_krw": "90000000", "priority": "High",
      "hiring_manager_id": "NX0010", "hr_owner": "Recruiter (demo)", "jd_link": "https://example.invalid/jd/1", "reason": "검증 인력 증원 (가상)"}


def test_seed_tos_listed_as_groups(env):
    c, conn = env
    lst = ok(c["recruiter"].get("/api/recruiting/tos?view=all"))
    n = conn.execute("SELECT COUNT(*) FROM requisitions").fetchone()[0]
    assert len(lst["rows"]) == n and all(r["source"] == "SEED" and r["approved"] == 1 for r in lst["rows"])
    act = ok(c["recruiter"].get("/api/recruiting/tos"))["rows"]
    assert len(act) == conn.execute("SELECT COUNT(*) FROM requisitions WHERE status NOT IN ('Filled','Cancelled')").fetchone()[0]
    done = ok(c["recruiter"].get("/api/recruiting/tos?view=completed"))["rows"]
    assert {r["status"] for r in done} <= {"COMPLETED", "CANCELLED"}


def test_to_request_4eyes(env):
    c, conn = env
    assert "승인 인원은 요청 인원 이하" in err(c["recruiter"].post("/api/recruiting/to-requests/validate", json={**TO, "approved_count": "4"}, headers=H))
    assert "대체 대상" in err(c["recruiter"].post("/api/recruiting/to-requests/validate", json={**TO, "req_type": "REPLACEMENT"}, headers=H))
    ok(c["recruiter"].post("/api/recruiting/to-requests/validate", json=TO, headers=H))
    ok(c["manager"].post("/api/corehr/requests", json={"type": "TO_OPEN", "payload": TO}, headers=H), 403)
    req = ok(c["recruiter"].post("/api/corehr/requests", json={"type": "TO_OPEN", "payload": TO}, headers=H))
    assert ok(c["recruiter"].get("/api/recruiting/tos"))["pending_requests"][0]["request_id"] == req["request_id"]
    assert conn.execute("SELECT COUNT(*) FROM to_groups").fetchone()[0] == 0                     # nothing before approval
    ok(c["recruiter"].post(f"/api/corehr/requests/{req['request_id']}/decision", json={"approve": True}, headers=H), 403)
    r = ok(c["hradmin"].post(f"/api/corehr/requests/{req['request_id']}/decision", json={"approve": True}, headers=H))
    assert r["status"] == "APPLIED"
    g = conn.execute("SELECT * FROM to_groups").fetchone()
    S["gid"] = g["group_id"]
    reqs = [x[0] for x in conn.execute("SELECT requisition_id FROM req_group_members WHERE group_id=? ORDER BY seq", (g["group_id"],))]
    assert len(reqs) == 2 and g["requested_count"] == 3 and g["approved_by"] == "U-HRADMIN" and g["requested_by"] == "U-RECRUIT"
    S["r1"], S["r2"] = reqs
    d = ok(c["recruiter"].get(f"/api/recruiting/tos/{S['gid']}"))
    assert d["status"] == "OPEN" and d["approved"] == 2 and d["open"] == 2 and d["hiring_manager"] and d["group"]["jd_link"]
    assert all(e["event"] == "OPEN" for e in d["events"]) and d["approved_date"] == TODAY
    S["mp"].setenv("HRIS_TODAY", "2027-01-31")                                                    # time passes: the rest happens after approval


def test_hold_resume_cancel_rules(env):
    c, conn = env
    assert "보류 사유" in err(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r2']}/status", json={"action": "HOLD"}, headers=H))
    ok(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r2']}/status", json={"action": "HOLD", "reason": "예산 재검토", "date": "2026-12-20"}, headers=H))
    d = ok(c["recruiter"].get(f"/api/recruiting/tos/{S['gid']}"))
    r2 = next(r for r in d["requisitions"] if r["requisition_id"] == S["r2"])
    assert r2["on_hold"] and r2["hold_days"] == 42 and d["status"] == "OPEN"                       # one of two still open
    ok(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r2']}/status", json={"action": "RESUME", "date": "2027-01-05"}, headers=H))
    r2 = next(r for r in ok(c["recruiter"].get(f"/api/recruiting/tos/{S['gid']}"))["requisitions"] if r["requisition_id"] == S["r2"])
    assert not r2["on_hold"] and r2["hold_days"] == 16
    assert "승인일" in err(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/status", json={"action": "HOLD", "reason": "x", "date": "2026-12-01"}, headers=H))
    assert "직접 변경 가능" in err(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/status", json={"action": "STATUS", "to": "Filled"}, headers=H))
    err(c["manager"].post(f"/api/recruiting/requisitions/{S['r1']}/status", json={"action": "HOLD", "reason": "x"}, headers=H), 403)
    with pytest.raises(Exception):
        conn.execute("UPDATE req_status_events SET reason='x'")                                   # append-only


def test_candidates_offer_decline_then_accept(env):
    c, conn = env
    a = ok(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/candidates", json={"channel": "Referral", "application_date": "2026-12-15"}, headers=H))["candidate_id"]
    b = ok(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/candidates", json={"channel": "Agency", "application_date": "2026-12-16"}, headers=H))["candidate_id"]
    assert "채널" in err(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/candidates", json={"channel": "Nope", "application_date": "2026-12-16"}, headers=H))
    ok(c["recruiter"].post(f"/api/recruiting/candidates/{a}/stage", json={"stage": "Interview", "date": "2026-12-20"}, headers=H))
    assert conn.execute("SELECT status FROM requisitions WHERE requisition_id=?", (S["r1"],)).fetchone()[0] == "Interview"   # auto move
    assert "되돌릴 수 없음" in err(c["recruiter"].post(f"/api/recruiting/candidates/{a}/stage", json={"stage": "Screen", "date": "2026-12-21"}, headers=H))
    assert "통화" in err(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/offers", json={"candidate_id": a, "offered_date": "2027-01-05", "currency": "USD", "annual_base": "1"}, headers=H))
    o1 = ok(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/offers", json={"candidate_id": a, "offered_date": "2027-01-05", "annual_base": "95000000",
                                                                                         "annual_pbb_target": "9500000", "signing_bonus": "5000000"}, headers=H))["offer_id"]
    assert "이미 있음" in err(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/offers", json={"candidate_id": b, "offered_date": "2027-01-05", "annual_base": "1"}, headers=H))
    assert conn.execute("SELECT status FROM requisitions WHERE requisition_id=?", (S["r1"],)).fetchone()[0] == "Offer"
    assert "거절 사유" in err(c["recruiter"].post(f"/api/recruiting/offers/{o1}/response", json={"status": "DECLINED", "response_date": "2027-01-08"}, headers=H))
    ok(c["recruiter"].post(f"/api/recruiting/offers/{o1}/response", json={"status": "DECLINED", "response_date": "2027-01-08", "decline_reason": "COUNTER_OFFER"}, headers=H))
    assert conn.execute("SELECT status FROM requisitions WHERE requisition_id=?", (S["r1"],)).fetchone()[0] == "Interview"
    assert "이미 결과" in err(c["recruiter"].post(f"/api/recruiting/offers/{o1}/response", json={"status": "ACCEPTED", "response_date": "2027-01-09"}, headers=H))
    with pytest.raises(Exception):
        conn.execute("UPDATE offers SET annual_base=1 WHERE offer_id=?", (o1,))                    # answered offers are locked
    o2 = ok(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r1']}/offers", json={"candidate_id": b, "offered_date": "2027-01-10", "annual_base": "92000000"}, headers=H))["offer_id"]
    ok(c["recruiter"].post(f"/api/recruiting/offers/{o2}/response", json={"status": "ACCEPTED", "response_date": "2027-01-12", "expected_start_date": "2027-03-02"}, headers=H))
    r = conn.execute("SELECT * FROM requisitions WHERE requisition_id=?", (S["r1"],)).fetchone()
    assert r["status"] == "Accepted" and r["accepted_candidate_id"] == b and r["expected_start_date"] == "2027-03-02"
    assert ok(c["recruiter"].get(f"/api/recruiting/tos/{S['gid']}"))["status"] == "ACCEPTED"
    S["cand"] = b


def test_hire_fills_and_group_completes(env):
    c, conn = env
    p = {"source": "TO", "requisition_id": S["r1"], "display_name": "가상직원 채용", "nationality": "KR", "hire_date": "2027-03-02",
         "office": "KR-Seoul", "currency": "KRW", "annual_base": "92000000"}
    req = ok(c["hrops"].post("/api/corehr/requests", json={"type": "HIRE", "payload": p}, headers=H))
    ok(c["hradmin"].post(f"/api/corehr/requests/{req['request_id']}/decision", json={"approve": True}, headers=H))
    eid = conn.execute("SELECT filled_employee_id FROM requisitions WHERE requisition_id=?", (S["r1"],)).fetchone()[0]
    d = ok(c["recruiter"].get(f"/api/recruiting/tos/{S['gid']}"))
    assert d["filled"] == 1 and d["started"] == 0 and d["status"] == "OPEN"                       # second headcount still open
    ok(c["recruiter"].post(f"/api/recruiting/requisitions/{S['r2']}/status", json={"action": "CANCEL", "reason": "1명으로 충분"}, headers=H))
    d = ok(c["recruiter"].get(f"/api/recruiting/tos/{S['gid']}"))
    assert d["status"] == "COMPLETED" and d["cancelled"] == 1
    assert any(r["group_id"] == S["gid"] for r in ok(c["recruiter"].get("/api/recruiting/tos?view=completed"))["rows"])
    card = ok(c["hradmin"].get(f"/api/employees/{eid}"))
    assert card["recruiting"][0]["group_id"] == S["gid"] and card["offer"]["annual_base"] == 92000000 and card["recruiting"][0]["channel"] == "Agency"


def test_participants_funnel(env):
    c, conn = env
    ok(c["recruiter"].post(f"/api/recruiting/tos/{S['gid']}/participants", json={"employee_id": "NX0010", "role": "DEFAULT"}, headers=H))
    ok(c["recruiter"].post(f"/api/recruiting/tos/{S['gid']}/participants", json={"employee_id": "NX0012", "role": "ACTUAL"}, headers=H))
    assert "앞 단계 이하" in err(c["recruiter"].put(f"/api/recruiting/tos/{S['gid']}/funnel", json={"Applied": "3", "Screen": "5"}, headers=H))
    ok(c["recruiter"].put(f"/api/recruiting/tos/{S['gid']}/funnel", json={"Applied": "40", "Screen": "12", "Interview": "5", "Offer": "2"}, headers=H))
    d = ok(c["recruiter"].get(f"/api/recruiting/tos/{S['gid']}"))
    assert {(p["employee_id"], p["role"]) for p in d["participants"]} == {("NX0010", "DEFAULT"), ("NX0012", "ACTUAL")}
    assert d["funnel_agg"]["Applied"]["n"] == 40 and d["funnel"]["Accepted"] == 1


def test_channels_costs_analytics(env):
    c, conn = env
    ch = ok(c["recruiter"].post("/api/recruiting/channels", json={"name": "Tech meetup", "channel_type": "OTHER"}, headers=H))["channel_id"]
    assert "이미" in err(c["recruiter"].post("/api/recruiting/channels", json={"name": "tech meetup", "channel_type": "OTHER"}, headers=H))
    k = ok(c["recruiter"].post("/api/recruiting/contracts", json={"channel_id": "CH-AGENCY", "vendor": "가상 서치펌", "fee_basis": "PCT_OF_BASE", "fee_value": "20",
                                                                  "start_date": "2026-01-01", "guarantee_days": "90"}, headers=H))["contract_id"]
    assert "%" in err(c["recruiter"].post("/api/recruiting/contracts", json={"channel_id": "CH-AGENCY", "vendor": "x", "fee_basis": "PCT_OF_BASE", "fee_value": "120", "start_date": "2026-01-01"}, headers=H))
    # 0018 contract terms: VAT treatment and a prepaid hire package (N hires paid up front); usage is display-only
    pk = ok(c["recruiter"].post("/api/recruiting/contracts", json={"channel_id": "CH-BOARD", "vendor": "가상 선급 플랫폼", "fee_basis": "PREPAID_PACK", "fee_value": "35000000", "currency": "KRW",
                                                                   "prepaid_hires": "10", "vat_mode": "EXCLUDED", "start_date": "2026-01-01", "end_date": "2027-01-01"}, headers=H))["contract_id"]
    assert "선급" in err(c["recruiter"].post("/api/recruiting/contracts", json={"channel_id": "CH-BOARD", "vendor": "x", "fee_basis": "PREPAID_PACK", "fee_value": "1", "currency": "KRW", "start_date": "2026-01-01"}, headers=H))
    assert "VAT" in err(c["recruiter"].post("/api/recruiting/contracts", json={"channel_id": "CH-BOARD", "vendor": "x", "fee_basis": "PCT_OF_BASE", "fee_value": "7", "vat_mode": "X", "start_date": "2026-01-01"}, headers=H))
    with pytest.raises(Exception):   # DB guard: a package needs amount + currency
        conn.execute("INSERT INTO channel_contracts(contract_id,channel_id,vendor,fee_basis,start_date,created_by,created_at,prepaid_hires) VALUES ('X1','CH-BOARD','x','OTHER','2026-01-01','SYS-SYNTHETIC-V2','t',5)")
    vk = {k["contract_id"]: k for ch_ in ok(c["recruiter"].get("/api/recruiting/channels"))["channels"] for k in ch_["contracts"]}
    assert vk[pk]["fee_basis"] == "OTHER" and vk[pk]["prepaid_hires"] == 10 and vk[pk]["vat_ko"] == "VAT 별도" and vk[pk]["prepaid_used"] >= 0
    assert vk[k]["vat_ko"] == "VAT 미기재"
    assert "귀속 TO" in err(c["recruiter"].post("/api/recruiting/costs", json={"cost_date": "2027-01-15", "cost_type": "DIRECT", "amount": "1", "currency": "KRW", "description": "x"}, headers=H))
    ok(c["recruiter"].post("/api/recruiting/costs", json={"cost_date": "2027-01-15", "cost_type": "DIRECT", "requisition_id": S["r1"], "contract_id": k, "amount": "18400000", "currency": "KRW", "description": "서치펌 수수료 20%"}, headers=H))
    ok(c["recruiter"].post("/api/recruiting/costs", json={"cost_date": "2027-01-15", "cost_type": "REFUND", "requisition_id": S["r1"], "channel_id": "CH-AGENCY", "amount": "400000", "currency": "KRW", "description": "정산 차액 환불"}, headers=H))
    sh = ok(c["recruiter"].post("/api/recruiting/costs", json={"cost_date": "2026-06-01", "cost_type": "SHARED", "amount": "12000000", "currency": "KRW", "description": "채용 사이트 연간 구독"}, headers=H))["cost_id"]
    bad = ok(c["recruiter"].post("/api/recruiting/costs", json={"cost_date": "2026-06-01", "cost_type": "SHARED", "channel_id": ch, "amount": "999", "currency": "KRW", "description": "오입력"}, headers=H))["cost_id"]
    ok(c["recruiter"].post(f"/api/recruiting/costs/{bad}/cancel", json={"reason": "금액 오입력"}, headers=H))
    with pytest.raises(Exception):
        conn.execute("DELETE FROM recruit_costs WHERE cost_id=?", (sh,))
    v = ok(c["recruiter"].get("/api/recruiting/channels"))
    ag = next(x for x in v["channels"] if x["channel_id"] == "CH-AGENCY")
    assert ag["contracts"][0]["active"] and ag["contracts"][0]["fee_value"] == 20
    a = ok(c["recruiter"].get("/api/analytics/recruiting"))
    agency = next(x for x in a["channels"] if x["channel"] == "Agency")
    assert agency["direct_krw"] == 18_000_000
    total_shared = sum(x["shared_alloc_krw"] for x in a["channels"])
    assert abs(total_shared - 12_000_000) <= len(a["channels"])                                   # allocated, not lost, cancelled row excluded
    assert a["offers"]["n"] == 2 and a["offers"]["accepted"] == 1 and a["offers"]["acceptance_pct"] == 50.0
    assert next(r for r in a["offers"]["decline_reasons"] if r["reason"] == "현 직장 카운터오퍼")["n"] == 1
    assert a["time_to_fill"] and a["stage_durations"] and "인과" in a["definitions"]["caution"]
    ok(c["comphr"].get("/api/analytics/recruiting"), 403)
    ok(c["employee"].get("/api/recruiting/tos"), 403)
    ok(c["hrops"].post("/api/recruiting/costs", json={"cost_date": "2027-01-15", "cost_type": "SHARED", "amount": "1", "currency": "KRW", "description": "x"}, headers=H), 403)



def test_cost_categories_referral_event(env):
    c, conn = env
    r = c["recruiter"]
    base = {"cost_date": "2027-02-01", "amount": "300000", "currency": "KRW"}
    assert "추천인" in err(r.post("/api/recruiting/costs", json={**base, "cost_type": "DIRECT", "requisition_id": S["r1"], "cost_category": "REFERRAL_BONUS", "description": "추천 보상"}, headers=H))
    assert "같음" in err(r.post("/api/recruiting/costs", json={**base, "cost_type": "DIRECT", "requisition_id": S["r1"], "cost_category": "REFERRAL_BONUS",
                                                                "referrer_employee_id": "NX0004", "employee_id": "NX0004", "description": "x"}, headers=H))
    ok(r.post("/api/recruiting/costs", json={**base, "cost_type": "DIRECT", "requisition_id": S["r1"], "cost_category": "REFERRAL_BONUS",
                                             "referrer_employee_id": "NX0004", "description": "사내추천 보상 1차"}, headers=H))
    assert "행사명" in err(r.post("/api/recruiting/costs", json={**base, "cost_type": "SHARED", "cost_category": "EVENT", "description": "x"}, headers=H))
    ok(r.post("/api/recruiting/costs", json={**base, "cost_type": "SHARED", "cost_category": "EVENT", "event_name": "가상 테크 채용 설명회",
                                             "period_start": "2027-02-01", "period_end": "2027-02-02", "description": "부스·운영비"}, headers=H))
    assert "추천인은" in err(r.post("/api/recruiting/costs", json={**base, "cost_type": "SHARED", "cost_category": "JOB_AD", "referrer_employee_id": "NX0004", "description": "x"}, headers=H))
    assert err(r.post("/api/recruiting/costs", json={**base, "cost_type": "SHARED", "cost_category": "NOPE", "description": "x"}, headers=H))
    v = ok(r.get("/api/recruiting/channels"))
    ref = next(k for k in v["costs"] if k["description"] == "사내추천 보상 1차")
    assert ref["category"] == "REFERRAL_BONUS" and not ref["category_inferred"] and ref["referrer_name"]
    ev = next(k for k in v["costs"] if k.get("event_name") == "가상 테크 채용 설명회")
    assert ev["category_ko"] == "채용 행사·캠페인"
    b = {(x["year"], x["category"]): x for x in v["by_category"]}
    assert b[("2027", "사내추천 보상")]["krw"] >= 300000 and b[("2027", "채용 행사·캠페인")]["krw"] == 300000
    # older rows keep NULL in the DB; the category is only inferred for display
    assert conn.execute("SELECT COUNT(*) FROM recruit_costs WHERE cost_category IS NULL").fetchone()[0] > 0

def test_quality_clean(env):
    c, conn = env
    from verify.quality import run_quality
    r = run_quality(conn, persist=False)
    fails = [x for x in r["results"] if x["status"] == "FAIL"]
    assert not fails, fails
