"""Lightweight recruiting (V2_PRODUCT_SPEC §10) in a real browser. Own throw-away DB + server. Tests run in file order.

Run:  $env:HRIS_BROWSER_TESTS=1; .\\.venv\\Scripts\\python.exe -m pytest -q tests/browser
"""
import os
from urllib.parse import urljoin

import pytest

if not os.environ.get("HRIS_BROWSER_TESTS"):
    pytest.skip("browser tests: set HRIS_BROWSER_TESTS=1", allow_module_level=True)

from test_v2_browser import ERRORS, TODAY, approve_all, base, browser, login, pick, shot  # noqa: F401

H = {"X-Requested-With": "nexora"}
S = {}


def api(page, url):
    r = page.request.get(urljoin(page.url, url))
    assert r.ok, (url, r.status, r.text()[:300])
    return r.json()


def modal_ok(page, toast):
    """Click OK; every save here shows a toast and then reloads the page -> wait for that reload, report the modal text on failure."""
    try:
        with page.expect_navigation(timeout=10000):
            page.locator(".modal [data-ok]").click()
            page.locator(".toast", has_text=toast).wait_for(timeout=8000)
    except Exception:
        shot(page, "fail_modal")
        raise AssertionError(page.locator(".modal").inner_text() if page.locator(".modal").count() else "no modal / no reload")
    page.wait_for_load_state("load")


# R1. 채용 메뉴: 하위 탭 3개, 진행 중 / 완료 탭, 필터 유지
def test_r1_lists(browser, base):
    page = login(browser, base, "recruiter")
    page.goto(base + "/recruiting.html")
    for t in ("채용 TO 관리", "채용 채널 및 비용", "채용 분석"):
        page.locator(".subnav a", has_text=t).wait_for()
    page.locator("#res tbody tr").first.wait_for()
    n_active = page.locator("#res tbody tr").count()
    assert n_active == api(page, "/api/recruiting/tos")["rows"].__len__()
    page.click(".tabs button[data-v=completed]")
    page.wait_for_function("location.search.includes('view=completed')")
    assert page.locator("#res tbody tr").count() > n_active                   # historical filled TOs
    page.locator("#res .tag", has_text="완료").first.wait_for()
    shot(page, "r01_completed")
    page.click(".tabs button[data-v=active]")
    page.fill("#f input[name=q]", "Firmware")
    page.click("#f button.primary")
    page.wait_for_function("location.search.includes('q=Firmware')")
    rows = page.locator("#res tbody tr").all_inner_texts()
    assert rows and len(rows) < n_active and all("Firmware" in t for t in rows)   # job title or org name
    shot(page, "r01_active")
    page.context.close()


# R2. TO 요청(2명) -> HR 관리자 승인 -> 그룹 1건·채용 건 2건 오픈
def test_r2_to_request_approve(browser, base):
    page = login(browser, base, "recruiter")
    page.goto(base + "/recruiting.html")
    page.locator("#res tbody tr").first.wait_for()                            # handlers bound after the list renders
    page.click("#newTo")
    m = page.locator(".modal")
    m.locator("input[name=job_title]").fill("Verification Engineer (브라우저)")
    pick(page, ".modal", "org_id", "Verification")
    m.locator("input[name=requested_count]").fill("3")
    m.locator("input[name=approved_count]").fill("4")
    m.locator("input[name=target_start_date]").fill("2027-05-03")
    m.locator("input[name=budget_base_krw]").fill("90000000")
    m.locator("textarea[name=reason]").fill("검증 인력 증원 (가상)")
    m.locator("[data-ok]").click()
    m.get_by_text("승인 인원은 요청 인원 이하").wait_for()                        # server validation shown in the modal
    m.locator("input[name=approved_count]").fill("2")
    pick(page, ".modal", "hiring_manager_id", "NX0010")
    modal_ok(page, "결재 요청했습니다")
    page.get_by_text("승인 대기 TO 요청 1건").wait_for()
    shot(page, "r02_pending")
    page.context.close()
    approve_all(browser, base, "TO 오픈")
    page = login(browser, base, "recruiter")
    page.goto(base + "/recruiting.html?q=브라우저")
    row = page.locator("#res tr", has_text="Verification Engineer (브라우저)")
    row.wait_for()
    S["gid"] = row.locator("a[href^='to.html']").first.inner_text()
    assert S["gid"].startswith("TG")
    page.context.close()


# R3. TO 상세: 후보자 추가 -> 면접 -> 오퍼 -> 거절(사유) -> 두 번째 후보자 오퍼 -> 수락
def test_r3_candidates_offers(browser, base):
    page = login(browser, base, "recruiter")
    page.goto(f"{base}/to.html?id={S['gid']}")
    reqs = page.locator("[data-cand]")
    reqs.first.wait_for()
    assert reqs.count() == 2
    S["r1"], S["r2"] = reqs.first.get_attribute("data-cand"), reqs.nth(1).get_attribute("data-cand")
    for ch in ("Referral", "Agency"):
        page.locator(f"[data-cand='{S['r1']}']").click()
        page.locator(".modal select[name=channel]").select_option(ch)
        modal_ok(page, "추가했습니다")
    page.locator("[data-stage]").first.click()
    page.locator(".modal select[name=stage]").select_option("Interview")
    modal_ok(page, "변경했습니다")
    page.locator("tr", has_text=S["r1"]).locator(".tag", has_text="진행 중").first.wait_for()   # requisition moved with the candidate
    page.locator(f"[data-offer='{S['r1']}']").click()
    m = page.locator(".modal")
    m.locator("select[name=candidate_id]").select_option(index=1)
    m.locator("input[name=annual_base]").fill("95000000")
    m.locator("input[name=signing_bonus]").fill("5000000")
    modal_ok(page, "오퍼를 등록했습니다")
    page.locator("[data-resp]").click()
    m = page.locator(".modal")
    m.locator("select[name=status]").select_option("DECLINED")
    m.locator("[data-ok]").click()
    m.get_by_text("거절 사유").first.wait_for()
    m.locator("select[name=decline_reason]").select_option("COUNTER_OFFER")
    modal_ok(page, "기록했습니다")
    page.get_by_text("현 직장 카운터오퍼").wait_for()
    page.locator(f"[data-offer='{S['r1']}']").click()
    page.locator(".modal select[name=candidate_id]").select_option(index=1)       # the declined candidate is no longer offered
    page.locator(".modal input[name=annual_base]").fill("92000000")
    modal_ok(page, "오퍼를 등록했습니다")
    page.locator("[data-resp]").click()
    m = page.locator(".modal")
    m.locator("select[name=status]").select_option("ACCEPTED")
    m.locator("input[name=expected_start_date]").fill("2027-03-02")
    modal_ok(page, "기록했습니다")
    page.locator("tr", has_text=S["r1"]).locator(".tag", has_text="오퍼 수락").first.wait_for()
    page.get_by_text("입사 등록은 인사 담당").wait_for()                       # recruiter cannot create employees
    page.evaluate("scrollTo(0, 0)")
    shot(page, "r03_to_detail")
    page.context.close()


# R4. 보류 -> 재개 -> 면접관(기본 vs 실제) -> 퍼널 집계
def test_r4_hold_participants_funnel(browser, base):
    page = login(browser, base, "recruiter")
    page.goto(f"{base}/to.html?id={S['gid']}")
    r2 = S["r2"]
    page.locator(f"[data-hold='{r2}']").wait_for()
    page.locator(f"[data-hold='{r2}']").click()
    page.locator(".modal textarea[name=reason]").fill("예산 재검토")
    modal_ok(page, "보류했습니다")
    page.locator("tr", has_text=r2).locator(".tag", has_text="보류").wait_for()
    page.locator(f"[data-hold='{r2}']").click()
    modal_ok(page, "재개했습니다")
    page.click("#addPart")
    pick(page, ".modal", "employee_id", "NX0010")
    modal_ok(page, "추가했습니다")
    page.click("#addPart")
    pick(page, ".modal", "employee_id", "NX0012")
    page.locator(".modal select[name=role]").select_option("ACTUAL")
    modal_ok(page, "추가했습니다")
    page.get_by_text("기본 면접관").first.wait_for()
    page.get_by_text("실제 참여").first.wait_for()
    page.click("#agg")
    m = page.locator(".modal")
    m.locator("input[name=Applied]").fill("3")
    m.locator("input[name=Screen]").fill("5")
    m.locator("[data-ok]").click()
    m.get_by_text("앞 단계 이하").wait_for()
    m.locator("input[name=Applied]").fill("40")
    modal_ok(page, "저장했습니다")
    page.locator("td", has_text="40").first.wait_for()
    page.get_by_text("보류", exact=True).first.wait_for()                     # history shows the hold
    shot(page, "r04_to_hold_funnel")
    page.context.close()


# R5. 입사 승인(TO 연계) -> 충원 1 -> 남은 1건 취소 -> 완료 탭 이동 · 인사기록카드 채용 이력
def test_r5_hire_complete(browser, base):
    page = login(browser, base, "hrops")
    p = {"source": "TO", "requisition_id": S["r1"], "display_name": "가상직원 채용브라우저", "nationality": "KR", "hire_date": "2027-03-02",
         "office": "KR-Seoul", "currency": "KRW", "annual_base": "92000000"}
    assert page.request.post(base + "/api/corehr/requests", data={"type": "HIRE", "payload": p}, headers=H).ok
    page.context.close()
    approve_all(browser, base, "가상직원 채용브라우저")
    page = login(browser, base, "recruiter")
    page.goto(f"{base}/to.html?id={S['gid']}")
    page.locator("tr", has_text=S["r1"]).locator(".tag", has_text="충원 완료").wait_for()
    page.locator(f"[data-cancel='{S['r2']}']").click()
    page.locator(".modal textarea[name=reason]").fill("1명으로 충분")
    modal_ok(page, "취소했습니다")
    page.locator(".tag", has_text="완료").first.wait_for()
    page.goto(base + "/recruiting.html?view=completed&q=브라우저")
    page.locator("#res tr", has_text=S["gid"]).wait_for()
    page.context.close()
    page = login(browser, base, "hradmin")
    eid = api(page, f"/api/recruiting/tos/{S['gid']}")["requisitions"][0]["filled_employee_id"]
    page.goto(f"{base}/employee.html?id={eid}&tab=hiring")
    page.get_by_text("수락한 오퍼").wait_for()
    page.locator("#tab a[href^='to.html']").first.click()
    page.wait_for_url(lambda u: "to.html" in u)
    page.get_by_text(S["gid"]).first.wait_for()
    shot(page, "r05_employee_hiring")
    page.context.close()


# R6. 채널 계약·비용(직접/공통) -> 취소 -> 분석에 반영
def test_r6_channels_costs(browser, base):
    page = login(browser, base, "recruiter")
    page.goto(base + "/recruit_channels.html")
    page.click("#addK")
    m = page.locator(".modal")
    m.locator("select[name=channel_id]").select_option("CH-AGENCY")
    m.locator("input[name=vendor]").fill("가상 서치펌")
    m.locator("select[name=fee_basis]").select_option("PCT_OF_BASE")
    m.locator("input[name=fee_value]").fill("20")
    m.locator("input[name=start_date]").fill("2026-01-01")
    m.locator("input[name=guarantee_days]").fill("90")
    modal_ok(page, "추가했습니다")
    page.get_by_text("기본연봉의 20%").wait_for()
    page.click("#addCost")
    m = page.locator(".modal")
    m.locator("select[name=cost_category]").select_option("AGENCY_FEE")
    m.locator("select[name=cost_type]").select_option("DIRECT")
    m.locator("select[name=channel_id]").select_option("CH-AGENCY")
    m.locator("input[name=amount]").fill("18400000")
    m.locator("input[name=description]").fill("서치펌 수수료 (가상)")
    m.locator("[data-ok]").click()
    m.get_by_text("귀속 TO").first.wait_for()                                   # direct cost needs a TO
    m.locator("select[name=requisition_id]").select_option(S["r1"])
    modal_ok(page, "기록했습니다")
    page.click("#addCost")
    m = page.locator(".modal")
    m.locator("select[name=cost_category]").select_option("JOB_AD")
    m.locator("select[name=cost_type]").select_option("SHARED")
    m.locator("input[name=amount]").fill("1000")
    m.locator("input[name=description]").fill("오입력")
    modal_ok(page, "기록했습니다")
    page.locator("tr", has_text="오입력").locator("[data-cancel]").click()
    page.locator(".modal textarea[name=reason]").fill("금액 오입력")
    modal_ok(page, "취소했습니다")
    page.locator("tr", has_text="오입력").locator(".tag", has_text="취소").wait_for()
    shot(page, "r06_channels")
    page.goto(base + "/recruit_analytics.html")
    page.get_by_text("채널별 지원 · 입사 · 비용").wait_for()
    page.locator("#ct canvas").wait_for()
    row = page.locator("tr", has_text="Agency").first
    assert row.locator('.won[title="18,400,000원"]').count() >= 1      # exact won on hover; shown as 1,840만원
    page.get_by_text("현 직장 카운터오퍼").wait_for()
    page.wait_for_timeout(1000)
    shot(page, "r06_analytics")
    page.context.close()


# R7. 권한: 보상 담당·직원은 채용 메뉴 없음, 서버 차단
def test_r7_permissions(browser, base):
    page = login(browser, base, "comphr")
    assert page.locator("nav a[href='recruiting.html']").count() == 0
    assert page.request.get(base + "/api/recruiting/tos").status == 403
    page.goto(base + "/to.html?id=" + S["gid"])
    page.locator(".errbox").wait_for()
    page.context.close()
    page = login(browser, base, "hrops")                                      # can view, cannot edit
    page.goto(f"{base}/to.html?id={S['gid']}")
    page.get_by_text("채용 건 (1건 = 1명)").wait_for()
    assert page.locator("#agg").count() == 0 and page.locator("[data-cand]").count() == 0
    assert page.request.post(base + "/api/recruiting/costs", data={"cost_date": TODAY, "cost_type": "SHARED", "amount": "1", "currency": "KRW", "description": "x"}, headers=H).status == 403
    page.context.close()


def test_rz_no_js_errors():
    assert ERRORS == [], ERRORS
