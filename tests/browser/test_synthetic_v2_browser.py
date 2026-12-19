"""Synthetic V2 demo profile + final UI/UX (Employee 360 modal, edu/career detail, refund display) in a real browser.

Own throw-away synthetic_v2 DB + server (never var/hris.db). Tests run in file order.
Run:  $env:HRIS_BROWSER_TESTS=1; .\\.venv\\Scripts\\python.exe -m pytest -q tests/browser/test_synthetic_v2_browser.py
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

if not os.environ.get("HRIS_BROWSER_TESTS"):
    pytest.skip("browser tests: set HRIS_BROWSER_TESTS=1", allow_module_level=True)

from test_v2_browser import ERRORS, ROOT, _port, browser, login, shot  # noqa: F401


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    db = tmp_path_factory.mktemp("browser_v2") / "hris_synthetic_v2.db"
    sys.path.insert(0, str(ROOT))
    from app.cli import build
    build(db, reset=True, profile="synthetic_v2")
    port = _port()
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=ROOT, env={**os.environ, "HRIS_DB": str(db)},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.2)
    yield f"http://127.0.0.1:{port}"
    proc.terminate()


def frame(page):
    return page.frame_locator(".emp-modal iframe")


# S1. 직원 목록 -> 이름 클릭 = 360 모달 (목록 필터 유지, 직접 URL, 전체 화면, ESC 닫기 후 포커스 복귀)
def test_s1_modal_from_directory(browser, base):
    page = login(browser, base, "hradmin")
    page.goto(base + "/employees.html?q=Harin")
    page.locator("tbody tr").first.wait_for()
    page.locator(".profile-badge", has_text="Synthetic V2").first.wait_for()       # demo profile is labelled
    page.locator("tbody tr", has_text="NX0096").first.click()
    f = frame(page)
    f.locator(".card-head h1", has_text="정하린").wait_for()
    assert "emp=NX0096" in page.url and "q=Harin" in page.url                              # list filter kept, deep link set
    assert page.locator("tbody tr").count() >= 1                                            # list still behind the modal
    box = page.locator(".emp-modal").bounding_box()
    assert 0.78 * 1440 <= box["width"] <= 1200 + 1 and box["height"] >= 0.84 * 900          # 80–90% / max 1200, 85–90% high
    assert f.locator(".shell, aside.side").count() == 0                                     # embed: no nested app shell
    page.locator(".emp-modal [data-newwin][href]").wait_for(state="attached")
    href = page.locator(".emp-modal [data-newwin]").get_attribute("href")
    assert href.startswith("employee.html?id=NX0096") and "embed" not in href
    shot(page, "s01_modal_basic")
    page.click(".emp-modal [data-full]")
    assert "full" in page.locator(".emp-modal").get_attribute("class")
    shot(page, "s01_modal_full")
    page.click(".emp-modal [data-full]")
    f.locator(".tabs button", has_text="학력").first.click()
    f.get_by_text("연구실").first.wait_for()
    page.keyboard.press("Escape")
    page.locator(".emp-modal").wait_for(state="detached")
    assert "emp=" not in page.url and "q=Harin" in page.url
    page.goto(base + "/employees.html?q=Harin&emp=NX0096")                                  # direct URL reopens the modal
    frame(page).locator(".card-head h1", has_text="정하린").wait_for()
    page.context.close()


# S2. 조직도 구성원 -> 같은 모달 (스택 없음)
def test_s2_modal_from_org(browser, base):
    page = login(browser, base, "hradmin")
    page.goto(base + "/org.html")
    page.locator(".onode").first.wait_for()
    page.locator(".onode").nth(1).click()
    page.locator(".memberlist a").first.wait_for()
    page.locator(".memberlist a").first.click()
    frame(page).locator(".card-head h1").wait_for()
    assert page.locator(".emp-modal").count() == 1
    shot(page, "s02_org_modal")
    page.click(".emp-modal [data-close]")
    page.locator(".emp-modal").wait_for(state="detached")
    page.context.close()


# S3. 학력·경력 상세 (박사후 연구원 출신 NX0007): 학교·학과·연구실(가상)·지도교수(가상), 경력 회사·직무
def test_s3_education_career(browser, base):
    page = login(browser, base, "hradmin")
    page.goto(base + "/employee.html?id=NX0007&tab=edu")
    page.get_by_text("최종 학력").first.wait_for()
    body = page.locator(".content").inner_text()
    assert "(가상)" in body or "fictional" in body                                          # lab / advisor marked fictional
    assert "박사" in body and "담당 업무" in body
    shot(page, "s03_edu_career")
    page.context.close()


# S4. 헤드헌팅 조기퇴사: 계약·수수료·보증·예상/확정 환급·순비용 (NX0008 부분 환급 확정)
def test_s4_hire_cost_refund(browser, base):
    page = login(browser, base, "hradmin")
    page.goto(base + "/employee.html?id=NX0008&tab=hiring")
    page.get_by_text("예상 환급").first.wait_for()
    body = page.locator(".content").inner_text()
    for s in ("계약 버전", "보증", "확정 환급", "순비용", "부분 환급 확정"):
        assert s in body, s
    assert page.locator('.content .won[title="13,532,400원"]').count() >= 1     # exact won on hover; shown as 1,353만원
    shot(page, "s04_hiring_refund")
    page.context.close()


# S5. 채용 담당: 환급 검토(NX0046) -> HR 확정 -> 순비용·할 일 반영
def test_s5_refund_confirm(browser, base):
    page = login(browser, base, "recruiter")
    page.goto(base + "/index.html")
    page.get_by_text("헤드헌팅 환급 확인").wait_for()
    page.goto(base + "/recruit_channels.html#refunds")
    row = page.locator("#refunds tr", has_text="NX0046")
    row.wait_for()
    assert "검토 중" in row.inner_text()
    shot(page, "s05_refunds")
    row.locator("[data-confirm]").click()
    m = page.locator(".modal")
    m.locator("[data-ok]").click()
    m.get_by_text("확정 근거").first.wait_for()                                              # note required (client validation)
    m.locator("select[name=status]").select_option("REFUNDED")
    assert m.locator("input[name=confirmed_refund_krw]").input_value() == "10296000"        # estimate prefilled, HR may change it
    m.locator("textarea[name=note]").fill("업체 회신 확인 (가상)")
    m.locator("[data-ok]").click()
    try:
        page.locator(".toast", has_text="확정했습니다").wait_for(timeout=8000)
    except Exception:
        shot(page, "s05_fail")
        raise AssertionError(m.inner_text() if m.count() else "no modal / no toast")
    page.wait_for_timeout(800)
    page.wait_for_load_state("load")
    row = page.locator("#refunds tr", has_text="NX0046")
    row.wait_for()
    assert "환급 확정" in row.inner_text() and "HR 확정" not in row.inner_text()
    r = page.request.get(base + "/api/workspace")
    assert r.ok and not r.json().get("pending", {}).get("refund_reviews")
    page.context.close()


# S6. TO 상세: 수락 후 입사 포기 · 병목 · HM
def test_s6_to_noshow(browser, base):
    page = login(browser, base, "recruiter")
    page.goto(base + "/to.html?id=RQ0060")
    page.get_by_text("수락 후 입사 포기").first.wait_for()
    page.locator("h3", has_text="병목 기록").wait_for()
    shot(page, "s06_to_noshow")
    page.goto(base + "/recruit_analytics.html")
    page.get_by_text("기록된 병목 구간").wait_for()
    page.context.close()


# S7. 권한: 일반 직원은 환급 API·타인 카드 불가, 매니저는 제한 개인정보(생년월일·휴대전화) 미노출
def test_s7_permissions(browser, base):
    page = login(browser, base, "employee")
    assert page.request.get(base + "/api/recruiting/refunds").status == 403
    assert page.request.get(base + "/api/employees/NX0008").status in (403, 404)
    page.context.close()
    page = login(browser, base, "manager")
    page.goto(base + "/employee.html?id=NX0010")
    page.locator(".card-head h1").wait_for()
    assert "생년월일" not in page.locator(".content").inner_text()
    page.context.close()
    assert not ERRORS, ERRORS


# S8. 조직도: 빈 공간 드래그 = 화면 이동(클릭·소속 변경 아님), 휠 확대, 중앙 정렬 · 요약 대시보드 인력 구성 + 조직 필터
def test_s8_org_pan_and_workforce(browser, base):
    page = login(browser, base, "hradmin")
    page.goto(base + "/org.html")
    page.locator(".onode").first.wait_for()
    page.locator(".onode").first.click()
    sel = page.locator(".onode.sel").get_attribute("data-o")
    n = page.locator(".onode").nth(1)
    b = n.bounding_box()
    page.mouse.move(b["x"] + 20, b["y"] + 20); page.mouse.down(); page.mouse.move(b["x"] + 160, b["y"] + 60, steps=8); page.mouse.up()
    assert page.locator(".onode.sel").get_attribute("data-o") == sel                    # a drag is not a click
    vp = page.locator("#vp").bounding_box()
    page.mouse.move(vp["x"] + 300, vp["y"] + 200); page.mouse.wheel(0, -300)
    page.wait_for_function("document.getElementById('zl').textContent !== '100%'")
    page.click("#ctr"); page.click("#fit")
    page.goto(base + "/summary.html?org_id=HW")
    page.locator("#wfb .kpi").first.wait_for()
    hw = int(page.locator("#wfb .kpi b").first.inner_text())
    assert 0 < hw < 180 and page.locator("#wff select").input_value() == "HW"
    shot(page, "s08_workforce")
    page.context.close()
    assert not ERRORS, ERRORS


# S9. HR Calendar: 월 이동·필터·일정 클릭(360 모달) · 홈 주요 일정 7/30일
def test_s9_hr_calendar(browser, base):
    page = login(browser, base, "hradmin")
    page.locator("#soonb .cal-li, #soonb .empty").first.wait_for()
    page.click("#soon [data-w='30']")
    n30 = page.locator("#soonb .cal-li").count()
    page.click("#soon [data-w='7']")
    assert page.locator("#soonb .cal-li").count() <= n30
    page.goto(base + "/calendar.html?m=2027-01")
    page.locator(".cal-d").first.wait_for()
    assert page.locator(".cal-head h2").inner_text() == "2027년 1월"
    n = page.locator(".cal-g .cal-ev").count()
    assert n > 0 and page.locator(".cal-ev", has_text="TO목표").count() > 0
    page.locator(".cal-f", has_text="채용").click()                         # filter off → recruiting chips gone, URL keeps it
    assert page.locator(".cal-g .cal-ev", has_text="TO목표").count() == 0 and "off=recruiting" in page.url
    page.click("#next"); page.locator(".cal-head h2", has_text="2027년 2월").wait_for()
    page.click("#prev"); page.locator(".cal-head h2", has_text="2027년 1월").wait_for()
    page.locator(".cal-f", has_text="채용").click()
    page.locator(".cal-g .cal-ev", has_text="휴직").first.click()           # employee event → Employee 360 modal
    frame(page).locator(".card-head").wait_for()
    shot(page, "s09_calendar")
    page.context.close()
    assert not ERRORS, ERRORS


# S10. 전망 탭: 확정·데이터·가정 분리, 시나리오 변경은 가정만 바꿈
def test_s10_forecast_tab(browser, base):
    page = login(browser, base, "comphr")
    page.goto(base + "/analytics.html?tab=4")
    page.locator(".fc-card").first.wait_for()
    card = page.locator(".fc-card").first
    conf, scen = card.locator(".fc-v").nth(0).locator("b").inner_text(), card.locator(".fc-v").nth(2).locator("b").inner_text()
    page.fill("#fcf input[name=fill_pct]", "0"); page.fill("#fcf input[name=exit_pct]", "0")
    page.click("#fcf button.primary")
    page.wait_for_function("""c => { const v = document.querySelectorAll('.fc-card')[0].querySelectorAll('.fc-v b'); return v[2].textContent !== c; }""", arg=scen)
    card = page.locator(".fc-card").first
    vals = [card.locator(".fc-v").nth(i).locator("b").inner_text() for i in (0, 2)]
    assert vals[0] == conf and float(vals[1].replace(",", "")) == float(conf.replace(",", ""))   # 0% fill + 0% exits → scenario = confirmed
    assert page.locator(".fc-cost").count() == 3
    shot(page, "s10_forecast")
    page.context.close()
    assert not ERRORS, ERRORS
