"""Headcount target pace, yearly comp tracking and the screen fixes in a real browser.

Run:  $env:HRIS_BROWSER_TESTS=1; .\\.venv\\Scripts\\python.exe -m pytest -q tests/browser
"""
import os

import pytest

if not os.environ.get("HRIS_BROWSER_TESTS"):
    pytest.skip("browser tests: set HRIS_BROWSER_TESTS=1", allow_module_level=True)

from test_v2_browser import ERRORS, base, browser, login, shot  # noqa: F401


# H1. 인원 목표: 목표 입력 → 결론·카드·본부 표 · 사유 없는 수정은 거절 · 이력
def test_h1_headcount_targets(browser, base):
    page = login(browser, base, "hrlead")
    page.goto(base + "/headcount.html?year=2027")
    page.locator("#ch canvas").first.wait_for()
    page.get_by_text("목표 인원이 아직 입력되지 않았습니다").wait_for()
    page.click("#edT")
    m = page.locator(".modal")
    m.locator("input[data-o='']").fill("230")
    m.locator("[data-ok]").click()
    page.get_by_text("2027년 말 목표 230명").wait_for()
    assert page.locator(".hc-cards .or-big").nth(1).inner_text().startswith("230")
    page.click("#edT")
    m = page.locator(".modal")
    m.locator("input[data-o='']").fill("231")
    m.locator("[data-ok]").click()
    m.locator(".errbox").get_by_text("사유").wait_for()
    m.locator("textarea[name=reason]").fill("브라우저 검수")
    m.locator("[data-ok]").click()
    page.get_by_text("2027년 말 목표 231명").wait_for()
    page.click("#hist")
    page.locator(".modal tbody tr").nth(1).wait_for()
    assert page.locator(".modal tbody tr").count() == 2
    shot(page, "h1_headcount_history")
    page.context.close()
    page = login(browser, base, "hradmin")                      # view only
    page.goto(base + "/headcount.html?year=2027")
    page.locator("#ch canvas").first.wait_for()
    assert page.locator("#edT").count() == 0
    page.context.close()


# H2. 연도별 보상 추적 · 복직 처리 버튼 · 평가 증빙 상세 · 증명서 화면
def test_h2_comp_tracking_and_fixes(browser, base):
    page = login(browser, base, "hrlead")
    page.goto(base + "/comptrack.html")
    page.locator("#wf canvas").first.wait_for()
    page.get_by_role("heading", name="인건비 변화 분해").wait_for()
    shot(page, "h2_comptrack")
    page.goto(base + "/leave.html")
    page.locator("#lv .tablewrap, #lv .empty").first.wait_for()
    if page.locator("[data-return]").count():                    # this DB may have nobody on leave today
        page.locator("[data-return]").first.click()
        page.locator(".modal input[name=actual_return_date]").wait_for()
        page.keyboard.press("Escape")
    rv = page.request.get(base + "/api/performance/reviews?year=2025").json()[0]["review_id"]
    page.goto(base + f"/review.html?id={rv}")
    page.locator(".rv-hero").wait_for()
    if page.locator("[data-evd]").count():
        page.locator("[data-evd]").first.click()
        page.locator(".modal").get_by_text("참여자").wait_for()
        page.keyboard.press("Escape")
    page.goto(base + "/certificates.html")
    page.locator(".ds-seg label", has_text="경력증명서").click()
    assert page.locator("input[name=period_start]").is_enabled()                # career period enabled only for 경력증명서
    assert "경 력 증 명 서" in page.locator(".paper-title").inner_text()          # live preview follows the choice
    page.locator(".ds-seg label", has_text="영문").click()
    assert page.locator(".paper-title").inner_text() == "Certificate of Career"
    page.locator(".ds-seg label", has_text="재직증명서").click()
    assert page.locator("input[name=period_start]").is_disabled()
    assert page.locator(".paper .seal").is_visible()
    page.context.close()
    assert ERRORS == [], ERRORS
