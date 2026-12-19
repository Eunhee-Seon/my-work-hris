"""Design-system v2 components (App.ds + additive grid/read/fields options) in a real browser, no server needed.

Run with the browser suite: HRIS_BROWSER_TESTS=1. Loads app.css (layer legacy) + ds.css (layer ds) + app.js into a blank page.
"""
import os
from pathlib import Path

import pytest

if not os.environ.get("HRIS_BROWSER_TESTS"):
    pytest.skip("browser tests: set HRIS_BROWSER_TESTS=1", allow_module_level=True)
pw = pytest.importorskip("playwright.sync_api")

A = Path(__file__).resolve().parents[2] / "web" / "assets"
CSS = "@layer legacy, ds;\n@layer legacy{" + (A / "app.css").read_text(encoding="utf-8") + "}\n@layer ds{" + (A / "ds.css").read_text(encoding="utf-8") + "}"
ROWS = "[{id:'1',n:'가',d:'개발',v:3},{id:'2',n:'나',d:'영업',v:1},{id:'3',n:'다',d:'인사',v:2}]"
COLS = "[{key:'id',label:'사번'},{key:'n',label:'이름'},{key:'d',label:'조직'},{key:'v',label:'값',num:true}]"


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        yield b
        b.close()


def blank(browser, ds=True, width=1440):
    page = browser.new_page(viewport={"width": width, "height": 900})
    html = f'<!doctype html><html><head><meta charset="utf-8"></head><body{" data-ds=2" if ds else ""}><div id="x"></div></body></html>'
    page.route("http://ds.test/**", lambda r: r.fulfill(body=html, content_type="text/html"))  # real origin: app.js needs localStorage
    page.goto("http://ds.test/")
    page.add_style_tag(content=CSS)
    page.add_script_tag(path=str(A / "app.js"))
    return page


def test_grade_badge_letter_and_palette(browser):
    p = blank(browser)
    p.evaluate("x.innerHTML = App.ds.grade('S') + App.ds.grade('D', {draft: true}) + App.ds.gradeChange('A', 'B')")
    s, d = p.locator(".ds-grade").nth(0), p.locator(".ds-grade").nth(1)
    assert s.inner_text() == "S" and d.inner_text() == "D"
    assert s.evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(43, 53, 68)"  # --ds-grade-s
    assert d.evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(255, 255, 255)"  # draft = outline
    assert p.locator(".ds-gchange .ds-grade").count() == 2
    p.close()


def test_components_unstyled_outside_opt_in(browser):
    p = blank(browser, ds=False)
    p.evaluate("x.innerHTML = App.ds.grade('S')")
    assert p.locator(".ds-grade").evaluate("e => getComputedStyle(e).backgroundColor") == "rgba(0, 0, 0, 0)"
    p.close()


def test_grade_distribution_labels_counts_and_share(browser):
    p = blank(browser)
    p.evaluate("x.innerHTML = App.ds.gradeDist({S: 1, A: 3, B: 6})")
    leg = p.locator(".ds-dist .leg").inner_text()
    for t in ("S 1 10%", "A 3 30%", "B 6 60%", "C 0 0%", "D 0 0%"):
        assert t in leg.replace("\n", " ")
    assert p.locator(".ds-dist .bar i").count() == 3
    p.close()


def test_stats_meter_and_menu(browser):
    p = blank(browser)
    p.evaluate("""x.innerHTML = App.ds.stats([{label:'완료율', value:'42', unit:'%', meter:42}, {label:'대상', value:'162', href:'#t'}])
      + App.ds.menu('일괄 작업', [{act:'a', label:'다음 차수'}, {act:'b', label:'확정', disabled:true, hint:'선택 필요'}])""")
    assert p.locator(".ds-stat").count() == 2 and p.locator("a.ds-stat").count() == 1
    assert p.locator("[role=meter]").get_attribute("aria-valuenow") == "42"
    p.click(".ds-menu summary")
    assert p.locator(".ds-menu").evaluate("d => d.open")
    p.mouse.click(5, 880)
    assert not p.locator(".ds-menu").evaluate("d => d.open")
    p.close()


def test_read_radios_option_and_legacy_default(browser):
    p = blank(browser)
    p.evaluate("x.innerHTML = App.ds.seg('kind', [['EMP','재직'],['CAREER','경력']], 'CAREER') + App.ds.choices('lang', [{value:'KO',label:'국문'},{value:'EN',label:'영문'}], 'KO')")
    assert p.evaluate("App.read(x, {radios: true})") == {"kind": "CAREER", "lang": "KO"}
    assert p.evaluate("App.read(x)") == {"kind": "CAREER", "lang": "EN"}  # legacy behaviour kept: last radio wins
    p.close()


def test_field_grid_hints_disabled_span(browser):
    p = blank(browser)
    p.evaluate("""x.innerHTML = App.ds.fgrid([{name:'a',label:'시작일',type:'date',hint:'경력증명서만'},{name:'b',label:'종료일',type:'date',disabled:true},
      {name:'c',label:'용도',span2:true}], {}, {cols: 4})""")
    assert p.locator(".ds-fgrid").evaluate("e => getComputedStyle(e).gridTemplateColumns.split(' ').length") == 4
    assert p.locator("input[name=b]").is_disabled() and p.locator(".field.span2").count() == 1
    assert "경력증명서만" in p.locator(".ds-hints").inner_text()
    p.close()


def test_grid_legacy_output_unchanged_without_options(browser):
    p = blank(browser)
    p.evaluate(f"App.grid(x, {{columns: {COLS}, rows: {ROWS}, key: 'id'}})")
    assert p.locator(".ds-cards, .ds-dense, .ds-sticky, .has-cards").count() == 0
    p.close()


def test_grid_sticky_dense_sort_and_cards(browser):
    p = blank(browser)
    p.evaluate(f"App.grid(x, {{columns: {COLS}, rows: {ROWS}, key: 'id', dense: true, sticky: 2, cards: r => `<a class='ds-card'>${{r.n}}</a>`}})")
    assert p.locator(".tablewrap.ds-dense.ds-sticky").count() == 1
    lefts = p.evaluate("[...document.querySelectorAll('tbody tr:first-child td.fix')].map(td => parseFloat(td.style.left))")
    assert len(lefts) == 2 and lefts[0] == 0 and lefts[1] > 0
    assert p.locator(".ds-cards").is_hidden()
    p.click("th[data-k=v]")
    assert p.locator("th[data-k=v]").get_attribute("aria-sort") == "ascending"
    assert p.locator("tbody tr:first-child td").nth(1).inner_text() == "나"
    p.set_viewport_size({"width": 390, "height": 800})
    assert p.locator(".ds-cards").is_visible() and p.locator(".tablewrap").is_hidden() and p.locator(".ds-card").count() == 3
    p.close()
