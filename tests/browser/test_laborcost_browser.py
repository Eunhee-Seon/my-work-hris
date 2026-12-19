"""Phase 6 인건비 tab in a real browser: estimate basis shown, totals match the API, small groups hidden, tab hidden without comp analytics."""
import os

import pytest

if not os.environ.get("HRIS_BROWSER_TESTS"):
    pytest.skip("browser tests: set HRIS_BROWSER_TESTS=1", allow_module_level=True)

from test_v2_browser import ERRORS, base, browser, login, shot  # noqa: F401


def test_lc_b1_tab_and_numbers(browser, base):
    page = login(browser, base, "comphr")
    page.goto(base + "/summary.html")
    page.locator(".subnav a[href='laborcost.html']").click()
    page.get_by_text("basis: ESTIMATE").wait_for()
    api = page.request.get(base + "/api/analytics/laborcost?by=org").json()
    total = round(api["total"]["monthly_krw"])                       # exact won: shown on hover (title) of the shared money format
    page.locator("table tr", has_text="합계").locator(f'.won[title="{total:,}원"]').first.wait_for()
    page.select_option("select[name=by]", "org")
    page.select_option("select[name=level]", "team")
    page.locator("table td .blank", has_text="n<5").first.wait_for()            # teams under k show n only
    page.select_option("select[name=col]", "position")
    page.get_by_text("교차:").wait_for()
    shot(page, "lc_b1")
    page.context.close()


def test_lc_b2_hidden_without_comp_analytics(browser, base):
    page = login(browser, base, "hradmin")
    page.goto(base + "/summary.html")
    page.locator(".subnav a").first.wait_for()
    assert page.locator(".subnav a[href='laborcost.html']").count() == 0
    assert page.request.get(base + "/api/analytics/laborcost").status == 403
    page.context.close()
