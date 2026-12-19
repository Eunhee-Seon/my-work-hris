"""V2 performance <-> compensation scenarios in a real browser (V2_PERFORMANCE_COMPENSATION_SPEC.md).

Run:  $env:HRIS_BROWSER_TESTS=1; .\\.venv\\Scripts\\python.exe -m pytest -q tests/browser
Own throw-away DB + server (module-scoped fixtures imported from test_v2_browser). Tests run in file order and share state.
Subject: NX0009 (2026 review open, 2025 review final), KRW pay.
"""
import io
import os
from urllib.parse import urljoin

import pytest

if not os.environ.get("HRIS_BROWSER_TESTS"):
    pytest.skip("browser tests: set HRIS_BROWSER_TESTS=1", allow_module_level=True)

from test_v2_browser import ERRORS, TODAY, approve_all, base, browser, login, shot  # noqa: F401  (fixtures re-used per module)

EID, RID = "NX0009", "RV-2026-NX0009"
H = {"X-Requested-With": "nexora"}
S = {}


def api(page, url):
    r = page.request.get(urljoin(page.url, url))
    assert r.ok, (url, r.status, r.text()[:300])
    return r.json()


# P1. 메뉴 구조: 5개 그룹, 연구 메뉴 없음, 역할별 노출
def test_p01_menu(browser, base):
    page = login(browser, base, "comphr")
    nav = page.locator("nav").first
    for g in ("Workspace", "Core HR", "Talent & Rewards", "Analytics", "Administration"):
        nav.get_by_text(g, exact=True).wait_for()
    for m in ("평가 관리", "보상 관리", "People Analytics", "시스템 설정"):
        assert nav.get_by_text(m, exact=True).count() >= 1, m
    assert nav.locator("a[href='research.html']").count() == 0
    shot(page, "p01_menu_comphr")
    page.context.close()
    page = login(browser, base, "manager")
    assert page.locator("nav a[href='compensation.html']").count() == 0
    assert page.request.get(base + "/api/comp/rounds").status == 403
    page.context.close()


# P2. Employee 360: 9개 탭 중 권한 있는 탭 + 헤더 요약(최근 평가·보상)
def test_p02_employee_360(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id={EID}")
    kf = page.locator(".keyfacts")
    kf.wait_for()
    assert "최근 확정 평가" in kf.inner_text() and "2025 B" in kf.inner_text()
    assert not any(w in kf.inner_text() for w in ("기본연봉", "인상률", "PBB", "Stock"))   # pay stays in the 보상 tab only
    tabs = page.locator(".tabs button").all_inner_texts()
    assert {"기본정보", "평가·성과", "보상"} <= set(tabs) and "제한정보" not in tabs and "기타 인사기록" in tabs
    shot(page, "p02_360_comphr")
    page.context.close()
    page = login(browser, base, "hradmin")
    page.goto(f"{base}/employee.html?id={EID}")
    page.locator(".tabs button").first.wait_for()
    tabs = page.locator(".tabs button").all_inner_texts()
    assert "보상" not in tabs and "기타 인사기록" in tabs                       # HR admin: no pay section
    d = api(page, f"/api/employees/{EID}")
    assert "performance" not in d and "compensation" not in d and "evidence" in d  # 평가·성과 tab = evidence only
    assert page.request.get(f"{base}/api/comp/changes/CMP-x").status in (403, 404)
    page.context.close()


# P3. 평가 목록 -> 필터 -> 평가 상세 -> 돌아가기 시 필터 유지
def test_p03_review_list_drilldown(browser, base):
    page = login(browser, base, "comphr")
    page.goto(base + "/performance.html")
    page.locator("#res td").first.wait_for()
    page.select_option("#f select[name=status]", "OPEN")
    page.fill("#f input[name=q]", EID)
    page.click("#f button.primary")
    page.wait_for_function("location.search.includes('q=')")
    page.wait_for_function("document.querySelectorAll('#res tbody tr').length === 1")
    row = page.locator("#res tr", has_text=EID)
    shot(page, "p03_review_list")
    row.locator(f"a[href='review.html?id={RID}']").click()
    page.wait_for_url(lambda u: "review.html" in u)
    page.locator("#ra button").first.wait_for()
    page.click("#back")
    page.wait_for_url(lambda u: "performance.html" in u)
    assert "status=OPEN" in page.url and f"q={EID}" in page.url
    page.wait_for_function("document.querySelectorAll('#res tbody tr').length === 1")      # filter restored after back
    page.locator("#res tr", has_text=EID).wait_for()
    page.context.close()


# P4. 평가 입력(점수·의견·평가자) + 성과자료 참조 연결
def test_p04_review_edit_and_evidence(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/review.html?id={RID}")
    page.click("#edit")
    m = page.locator(".modal")
    m.locator("select[name=performance_score]").select_option("4")
    m.locator("select[name=competency_score]").select_option("4")
    m.locator("textarea[name=comments]").fill("브라우저 검수: 목표 대비 우수")
    m.locator("select[name=prole]").select_option("EVALUATOR")
    box = m.locator(".field[data-f=pp] .picker")
    box.locator("[data-label]").fill("NX0010")
    box.locator(".opts div[data-i]").first.click()
    m.locator("[data-parts] .chip").first.wait_for()
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="저장했습니다").wait_for()
    page.wait_for_load_state("load")
    page.get_by_text("브라우저 검수: 목표 대비 우수").wait_for()
    page.locator(".rv-who a[href*='NX0010']").first.wait_for()          # evaluator now listed in the review header
    ev = page.locator("[data-ev]")
    if ev.count():
        ev.first.check()
        page.locator(".toast", has_text="평가 참조로 연결").wait_for()
        S["ev"] = ev.first.get_attribute("data-ev")
    shot(page, "p04_review_detail")
    page.context.close()


# P5. 평가 단계 진행 -> 확정 -> 잠금(입력 버튼 없음, 정정만)
def test_p05_review_finalize_locks(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/review.html?id={RID}")
    page.click("#next")                                                   # IN_REVIEW -> CALIBRATION
    page.wait_for_load_state("load")
    page.locator("#next", has_text="평가 확정").wait_for()
    page.click("#next")
    page.locator(".modal select[name=final_grade]").select_option("A")
    page.click(".modal [data-ok]")
    page.locator(".toast", has_text="확정했습니다").wait_for()
    page.wait_for_load_state("load")
    page.locator("#corr").wait_for()
    assert page.locator("#edit").count() == 0 and page.locator("[data-ev]").count() == 0
    if S.get("ev"):
        page.locator(".tag", has_text="참조됨").first.wait_for()
    r = page.request.put(f"{base}/api/performance/reviews/{RID}", data={"comments": "x"}, headers=H)
    assert r.status == 422                                                # server lock, not just hidden buttons
    shot(page, "p05_review_final")
    page.context.close()


# P6. 개별 연봉 변경: 유형 복수 선택 + 평가 명시 연결 -> 4-eyes 승인 -> 인상률·유형·연계 표시
def test_p06_comp_change_linked(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id={EID}&tab=comp")
    page.click(".card-head [data-act=comp]")
    m = page.locator(".modal")
    m.locator("input[name=effective_date]").fill(TODAY)
    cur = api(page, f"/api/employees/{EID}")["summary"]["comp"]["annual_base"]
    S["new_base"] = round(cur * 1.05)
    m.locator("input[name=annual_base]").fill(str(S["new_base"]))
    m.locator("[data-ok]").click()
    m.get_by_text("변경 유형을 1개 이상").first.wait_for()                  # server-side validation message shown in the modal
    m.locator("[data-ctype=PERF_MERIT]").check()
    m.locator("[data-ctype=MARKET]").check()
    m.locator("select[name=review_id]").select_option(RID)
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="결재 요청").wait_for()
    page.context.close()
    approve_all(browser, base, f"{EID} 보상 변경")
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id={EID}&tab=comp")
    row = page.locator("#tab tr", has_text=f"{S['new_base']:,}").first
    row.wait_for()
    t = row.inner_text()
    assert "+5%" in t and "성과평가 인상" in t and "시장 보상 조정" in t and "2026 A" in t
    shot(page, "p06_comp_history")
    row.locator("a[href^='compchange.html']").first.click()
    page.wait_for_url(lambda u: "compchange.html" in u)
    page.get_by_text("성과평가 인상").first.wait_for()
    page.locator(f"a[href='review.html?id={RID}']").first.wait_for()
    shot(page, "p06_compchange")
    page.click("#back")
    page.wait_for_url(lambda u: "employee.html" in u)
    page.context.close()


# P7. 시드 연봉 이력: 근거 없음 -> '미확인', 평가 상세에서 연계 보상 표시
def test_p07_unlinked_and_review_side(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id={EID}&tab=comp")
    page.locator("#tab .blank", has_text="미확인").first.wait_for()
    page.goto(f"{base}/review.html?id={RID}")
    page.get_by_text("연계 보상 결정").wait_for()
    page.locator("a[href^='compchange.html']").first.wait_for()
    page.context.close()


# P8. PBB 지급 등록: 목표 PBB vs 확정 지급액, 지급률 표시
def test_p08_pbb(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id={EID}&tab=comp")
    page.click("#addBonus")
    m = page.locator(".modal")
    m.locator("select[name=review_id]").select_option(RID)
    m.locator("input[name=amount]").fill("5000000")
    m.locator("select[name=payment_status]").select_option("SCHEDULED")
    m.locator("input[name=planned_date]").fill("2027-03-25")
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="등록했습니다").wait_for()
    page.wait_for_load_state("load")
    row = page.locator("#tab tr", has_text="5,000,000").first
    row.wait_for()
    assert "%" in row.inner_text()
    page.context.close()


# P9. 수당 등록 (자유 입력 종류)
def test_p09_allowance(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id={EID}&tab=comp")
    page.click("#addAllow")
    m = page.locator(".modal")
    m.locator("input[name=allowance_type]").fill("직책수당(가상)")
    m.locator("input[name=monthly_amount]").fill("200000")
    m.locator("input[name=valid_from]").fill(TODAY)
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="등록했습니다").wait_for()
    page.wait_for_load_state("load")
    page.locator("#tab td", has_text="직책수당(가상)").wait_for()
    shot(page, "p09_comp_tab")
    page.context.close()


# P10. 연봉조정 시작 -> 대상자 자동 로드 -> 인상률 입력 -> 변경 Base 자동 계산 -> 저장 -> 시뮬레이션
def test_p10_round_create_and_simulate(browser, base):
    page = login(browser, base, "comphr")
    page.goto(base + "/compensation.html")
    page.click("#newRound")
    m = page.locator(".modal")
    m.locator("input[name=name]").fill("2027 정기 연봉조정 (브라우저)")
    m.locator("input[name=effective_date]").fill("2027-04-01")
    m.locator("input[name=budget_krw]").fill("300000000")
    m.locator("input[name=fx_usd_krw]").fill("1400")
    m.locator("input[name=fx_basis_date]").fill("2027-03-01")
    m.locator("[data-ok]").click()
    page.wait_for_url(lambda u: "round.html" in u)
    S["round"] = page.url.split("id=")[1]
    page.fill("#lq", EID)
    row = page.locator("tr", has_text=EID).filter(has=page.locator("[data-k=bp]"))
    row.wait_for()
    assert "2026 A" in row.inner_text()                                   # latest final review shown as reference only
    assert row.locator("[data-k=bp]").input_value() == ""                 # no grade-based suggestion (plan values are HR input)
    row.locator("[data-k=bp]").fill("3")
    nb = round(S["new_base"] * 1.03)
    assert row.locator("[data-nb]").inner_text() == f"{nb:,}"
    row.locator("[data-k=type]").select_option("PERF_MERIT")
    row.locator("[data-k=link]").check()
    page.click("#save")
    page.locator(".toast", has_text="저장했습니다").wait_for()
    page.locator(".kpirow", has_text="연간 증가액").locator(f'.won[title="{nb - S['new_base']:,}원"]').first.wait_for()   # exact won on hover
    page.locator(".kpirow", has_text="잔여 ").locator(".won").first.wait_for()
    shot(page, "p10_round_sim")
    page.context.close()


# P11. 연봉조정표 Excel 내려받기 -> 그대로 업로드 -> 검증 통과(변경 없음, 중복 없음)
def test_p11_round_excel(browser, base, tmp_path):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/round.html?id={S['round']}")
    r = page.request.get(f"{base}/api/comp/rounds/{S['round']}/excel")
    assert r.ok and r.body()[:2] == b"PK"
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(r.body()))
    ws = wb.active
    hdr = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2):
        if row[0].value == "NX0012":
            row[hdr.index("제안 인상률(%)")].value = 2
            row[hdr.index("변경 유형")].value = "시장 보상 조정"
    f = tmp_path / "round.xlsx"
    wb.save(f)
    page.click("#xlUp")
    m = page.locator(".modal")
    m.locator("[data-file]").set_input_files(str(f))
    m.locator("[data-chk]").click()
    m.locator(".okmsg", has_text="검증 통과").wait_for()
    assert "변경 1" in m.locator(".okmsg").inner_text()
    shot(page, "p11_round_excel_preview")
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="반영했습니다").wait_for()
    page.context.close()


# P12. 결재 요청 -> 승인 전 실제 연봉 불변 -> 승인 -> 반영(효력일 기준 신규 이력)
def test_p12_round_submit_apply(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/round.html?id={S['round']}")
    page.click("#submit")
    page.click(".modal [data-ok]")
    page.locator(".toast", has_text="결재 요청했습니다").wait_for()
    page.get_by_text("승인 전에는 실제 연봉이 바뀌지 않습니다").first.wait_for()
    hist = api(page, f"/api/employees/{EID}")["compensation"]
    assert not any(h["valid_from"] == "2027-04-01" for h in hist)
    page.context.close()
    approve_all(browser, base, "연봉조정")
    page = login(browser, base, "comphr")
    page.goto(f"{base}/round.html?id={S['round']}")
    page.locator(".tag", has_text="직원별 보상 이력 생성됨").wait_for()
    hist = api(page, f"/api/employees/{EID}")["compensation"]
    assert any(h["valid_from"] == "2027-04-01" and h["pct"] == 3.0 for h in hist)
    shot(page, "p12_round_applied")
    page.context.close()


# P13. 포상 등록·취소 (기타 인사기록)
def test_p13_awards(browser, base):
    page = login(browser, base, "hrops")
    page.goto(f"{base}/employee.html?id={EID}&tab=other")
    page.click("#addAward")
    m = page.locator(".modal")
    m.locator("input[name=award_date]").fill("2026-11-30")
    m.locator("input[name=award_type]").fill("우수 프로젝트상(가상)")
    m.locator("[name=reason]").fill("검증 플랫폼 일정 단축")
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="등록했습니다").wait_for()
    page.wait_for_load_state("load")
    page.locator("#tab td", has_text="우수 프로젝트상(가상)").wait_for()
    assert page.get_by_text("징계").count() == 0 or page.locator("#addDisc").count() == 0   # HR ops: no discipline section
    shot(page, "p13_awards")
    page.context.close()


# P14. 징계: 상담 접수(징계 이력 아님) -> 확정(필수값) -> 변경 이력, HR 관리자만 열람
def test_p14_discipline(browser, base):
    page = login(browser, base, "hradmin")
    page.goto(f"{base}/employee.html?id={EID}&tab=other")
    page.click("#addDisc")
    m = page.locator(".modal")
    m.locator("select[name=stage]").select_option("CONSULTATION")
    m.locator("[name=reason]").fill("근태 관련 상담 (가상)")
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="등록했습니다").wait_for()
    page.wait_for_load_state("load")
    page.locator("[data-editdisc]").first.click()
    m = page.locator(".modal")
    m.locator("select[name=stage]").select_option("CONFIRMED")
    m.locator("[name=change_reason]").fill("조사 후 확정")
    m.locator("[data-ok]").click()
    m.locator(".errbox, .toast").first.wait_for()                         # missing action_type/decision fields -> rejected
    assert page.locator(".modal").count() == 1
    m.locator("input[name=action_type]").fill("견책")
    m.locator("input[name=decision_date]").fill("2026-12-01")
    m.locator("input[name=effective_date]").fill("2026-12-02")
    m.locator("input[name=decided_by]").fill("인사위원회(가상)")
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="변경했습니다").wait_for()
    page.wait_for_load_state("load")
    page.locator("[data-discrev]").first.click()
    page.locator(".modal td", has_text="조사 후 확정").wait_for()
    shot(page, "p14_discipline_rev")
    page.context.close()
    page = login(browser, base, "comphr")
    d = api(page, f"/api/employees/{EID}")
    assert "discipline" not in d and not any(e["kind"] == "징계" for e in d["timeline"])
    page.context.close()


# P15. 통합 인사 연대기: 원천 기록에서 구성 -> 항목 클릭 -> 해당 기록
def test_p15_timeline(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id={EID}&tab=history")
    tl = page.locator("#chron")
    tl.locator(".ch-kind", has_text="평가").first.wait_for()
    kinds = set(tl.locator(".ch-kind").all_inner_texts())
    assert {"입사", "평가", "보상", "포상"} <= kinds and "징계" not in kinds, kinds
    # pay amounts are masked until the viewer ticks "금액 보기" (view only, not stored)
    pay = tl.locator(".ch-list li.g-pay .ch-t").first
    assert "•••" in pay.inner_text()
    page.check("#chAmt")
    assert "•••" not in tl.locator(".ch-list li.g-pay .ch-t").first.inner_text()
    tl.locator("[data-cf=perf]").click()
    assert set(tl.locator(".ch-kind").all_inner_texts()) == {"평가"}
    tl.locator("[data-cf=all]").click()
    shot(page, "p15_timeline")
    tl.locator(f"a[href='review.html?id={RID}']").first.click()
    page.wait_for_url(lambda u: "review.html" in u)
    page.go_back()
    page.locator("#chron .ch-list").first.wait_for()
    assert "tab=history" in page.url
    page.context.close()


# P16. 평가 결과 Excel 일괄 반영 (다른 직원 1명 확정)
def test_p16_review_excel(browser, base, tmp_path):
    page = login(browser, base, "comphr")
    page.goto(base + "/performance.html?year=2026")
    r = page.request.get(f"{base}/api/excel/templates/reviews?year=2026")
    assert r.ok
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(r.body()))
    ws = wb.active
    hdr = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2):
        if row[0].value == "NX0024":
            row[hdr.index("최종등급")].value = "B"
            row[hdr.index("성과평가(1-5)")].value = 3
    f = tmp_path / "reviews.xlsx"
    wb.save(f)
    page.click(".ds-menu summary")                                       # 일괄 작업 메뉴 → Excel 일괄 반영
    page.click(".ds-menu [data-act=xl]")
    m = page.locator(".modal")
    m.locator("[data-file]").set_input_files(str(f))
    m.locator("[data-chk]").click()
    m.locator(".okmsg", has_text="검증 통과").wait_for()
    assert "확정 1" in m.locator(".okmsg").inner_text()
    shot(page, "p16_review_excel")
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="반영했습니다").wait_for()
    rv = api(page, "/api/performance/reviews/RV-2026-NX0024")
    assert rv["status"] == "FINAL" and rv["final_grade"] == "B"
    page.context.close()


# P17. 평가·보상 분석: 명시 연결만 집계, n·기준일·환율·유의사항 표시
def test_p17_analytics(browser, base):
    page = login(browser, base, "comphr")
    page.goto(base + "/perfcomp.html")
    page.get_by_text("평가등급별 인상률").wait_for()
    page.locator("#cg canvas").wait_for()
    a = api(page, "/api/analytics/perfcomp")
    assert a["link"]["n_linked"] >= 2                                     # P6 + P10 rounds linked explicitly
    page.get_by_text("인과 아님").first.wait_for()
    page.get_by_text("기준일").first.wait_for()
    page.wait_for_timeout(1200)
    shot(page, "p17_perfcomp_analytics")
    page.context.close()
    page = login(browser, base, "manager")
    page.goto(base + "/perfcomp.html")
    page.locator(".errbox").wait_for()
    page.context.close()


# P18. 시스템 설정: 결정값·코드 확인, 퇴사 세부 사유 추가(HR 관리자)
def test_p18_settings(browser, base):
    page = login(browser, base, "hradmin")
    page.goto(base + "/settings.html")
    page.locator("td", has_text="grade_to_comp_policy").wait_for()
    page.click("#addr")
    m = page.locator(".modal")
    m.locator("select[name=parent_code]").select_option(index=1)
    m.locator("input[name=name]").fill("브라우저 검수 세부 사유")
    m.locator("[data-ok]").click()
    page.wait_for_load_state("load")
    page.locator("td", has_text="브라우저 검수 세부 사유").wait_for()
    shot(page, "p18_settings")
    page.context.close()
    page = login(browser, base, "employee")
    assert page.request.get(base + "/api/settings").status == 403
    page.goto(base + "/settings.html")
    page.locator(".errbox").wait_for()
    page.context.close()


def test_pz_no_js_errors():
    assert ERRORS == [], ERRORS
