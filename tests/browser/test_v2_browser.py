"""V2 acceptance scenarios in a real browser (Playwright + locally installed Chrome).

Run:  $env:HRIS_BROWSER_TESTS=1; .\\.venv\\Scripts\\python.exe -m pytest -q tests/browser
Skipped by default (needs Chrome + playwright). Uses its own throw-away DB and port; screenshots go to $HRIS_SHOTS (optional).
Scenarios follow V2 spec §8 (1–10) plus the exit-interview requirement. Tests run in file order and share state.
"""
import io
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

if not os.environ.get("HRIS_BROWSER_TESTS"):
    pytest.skip("browser tests: set HRIS_BROWSER_TESTS=1", allow_module_level=True)
pw = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parents[2]
PW = "nexora-demo"
TODAY = "2026-12-12"
SHOTS = os.environ.get("HRIS_SHOTS")


def _port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    db = tmp_path_factory.mktemp("browser") / "hris.db"
    sys.path.insert(0, str(ROOT))
    from app.cli import build
    from app import db as dbm
    from app.services.analytics import publish
    build(db, reset=True)
    publish(dbm.connect(db))
    port = _port()
    env = {**os.environ, "HRIS_DB": str(db)}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=ROOT, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.2)
    yield url
    proc.terminate()


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        yield b
        b.close()


ERRORS = []


def login(browser, base, user):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
    page = ctx.new_page()
    page.on("pageerror", lambda e: ERRORS.append(f"{user}: {e}"))
    page.on("dialog", lambda d: d.accept())
    page.goto(base + "/login.html")
    page.fill("input[name=login]", user)
    page.fill("input[name=password]", PW)
    page.click("button.primary")
    page.wait_for_url(lambda u: "login.html" not in u)
    page.wait_for_selector(".content")
    return page


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=False)


def pick(page, scope, field, query, choose=None):
    """Type into a search picker and click the first (or matching) option."""
    box = page.locator(f"{scope} .field[data-f={field}] .picker" if field else f"{scope} .picker").first
    box.locator("[data-label]").fill(query)
    opt = box.locator(".opts div[data-i]")
    opt.first.wait_for()
    (opt.filter(has_text=choose).first if choose else opt.first).click()


def approve_all(browser, base, summary_text):
    page = login(browser, base, "hradmin")
    page.goto(base + "/corehr.html")
    row = page.locator("tr", has_text=summary_text).first
    row.wait_for()
    row.locator("button[data-a='1']").click()
    page.locator(".toast", has_text="반영 완료").wait_for()
    page.context.close()


S = {}


# 1. 신규 직원 등록 -> 승인 -> 목록 -> 인사기록카드
def test_1_hire(browser, base):
    page = login(browser, base, "hrops")
    shot(page, "00_home_hrops")
    page.goto(base + "/hire.html")
    page.check("input[name=source][value=DIRECT]")
    page.fill("textarea[name=direct_reason]", "브라우저 검수 직접 등록")
    page.click("#next")
    page.fill("input[name=display_name]", "가상직원 브라우저")
    page.fill("input[name=name_en]", "Browser Synthetic")
    page.select_option("select[name=nationality]", "KR")
    page.fill("input[name=hire_date]", TODAY)
    page.click("#next")
    pick(page, "#wbody", "org_id", "Verification", "Design Verification")
    page.select_option("select[name=job_title]", "Verification Engineer")
    page.select_option("select[name=work_country]", "KR")
    page.select_option("select[name=office]", "KR-Seoul")
    page.click("#next")
    page.click("[data-addrow=education]")
    m = page.locator(".modal")
    m.locator("select[name=degree]").select_option("Master")
    m.locator("input[name=school_code]").fill("SYN-UNI-A")
    m.locator("input[name=major]").fill("EE")
    m.locator("input[name=start_date]").fill("2019-03-01")
    m.locator("input[name=end_date]").fill("2021-02-28")
    m.locator("[data-ok]").click()
    page.click("#next")
    page.fill("input[name=annual_base]", "80000000")
    page.click("#next")
    page.locator("#impact .okmsg").wait_for()
    shot(page, "01_hire_confirm")
    page.click("#submit")
    page.get_by_text("결재 요청 완료").wait_for()
    page.context.close()
    approve_all(browser, base, "가상직원 브라우저")
    page = login(browser, base, "hradmin")
    page.goto(base + "/employees.html?q=Browser")
    page.locator("tbody tr").first.wait_for()
    assert page.locator("tbody tr").count() == 1
    shot(page, "02_directory")
    page.locator("tbody tr").first.click()                                  # UI_UX final §5: opens the Employee 360 modal (list kept behind)
    page.frame_locator(".emp-modal iframe").locator(".card-head h1", has_text="가상직원 브라우저").wait_for()
    S["eid"] = page.url.split("emp=")[1].split("&")[0]
    shot(page, "03_card_basic")
    page.context.close()


# 2. 학력·경력 추가·수정 -> 저장 후 재조회
def test_2_record_edit(browser, base):
    page = login(browser, base, "hrops")
    page.goto(f"{base}/employee.html?id={S['eid']}&tab=career")
    page.click("[data-add=career]")
    m = page.locator(".modal")
    m.locator("input[name=company_code]").fill("SYN-EMP-B")
    m.locator("input[name=job_family]").fill("Verification")
    m.locator("input[name=start_date]").fill("2021-03-01")
    m.locator("input[name=end_date]").fill("2026-11-30")
    m.locator("[data-ok]").click()
    page.wait_for_load_state("load")
    page.locator("#tab td", has_text="SYN-EMP-B").wait_for()
    page.goto(f"{base}/employee.html?id={S['eid']}&tab=edu")
    page.locator("[data-edit=education]").first.click()
    page.locator(".modal input[name=lab_name]").fill("Verification Lab")
    page.locator(".modal [data-ok]").click()
    page.wait_for_load_state("load")
    page.locator("#tab td", has_text="Verification Lab").wait_for()
    page.reload()
    page.locator("#tab td", has_text="Verification Lab").wait_for()          # persisted after reload
    shot(page, "04_card_education")
    page.context.close()


# 3. 조직 신설 -> 직원 발령 -> 현재 조직도 반영 -> 과거 조직도 확인
def test_3_org_create_assign(browser, base):
    page = login(browser, base, "hrops")
    page.goto(base + "/org.html")
    page.locator(".onode").first.wait_for()
    shot(page, "05_org_chart")
    page.locator(".onode", has_text="CTO").first.click()                    # click -> sub-level opens
    page.locator(".onode", has_text="SW R&D Group").wait_for()
    page.locator(".onode", has_text="SW R&D Group").click()
    page.locator(".onode", has_text="Firmware").wait_for()
    page.locator("#side h2", has_text="SW R&D Group").wait_for()
    shot(page, "06_org_expanded")
    page.click("#planBtn")
    m = page.locator(".modal")
    m.locator("input[name=effective_date]").fill(TODAY)
    m.locator("[data-newop]").select_option("CREATE")
    m.locator("[data-opf] [data-k=name]").fill("Platform Reliability")
    m.locator("[data-opf] [data-k=parent]").select_option("SW")
    m.locator("[data-addop]").click()
    m.locator("[data-newop]").select_option("ASSIGN")
    pick(page, ".modal [data-opf]", None, "NX0028")
    m.locator("[data-opf] [data-k=org_id]").select_option("Platform Reliability")
    m.locator("[data-addop]").click()
    m.locator("[data-pv]").click()
    m.locator("[data-impact] .okmsg").wait_for()
    shot(page, "07_reorg_preview")
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="결재 요청").wait_for()
    page.context.close()
    approve_all(browser, base, "조직개편")
    page = login(browser, base, "hradmin")
    page.goto(base + "/org.html")
    page.fill("#osearch", "Platform Rel")
    page.locator("#sres div[data-org]").first.click()
    page.locator("#side h2", has_text="Platform Reliability").wait_for()
    page.locator("#side .memberlist a").first.wait_for()
    shot(page, "08_org_new_team")
    page.fill("#asof", "2026-12-11")
    page.dispatch_event("#asof", "change")
    page.locator(".pastbanner").wait_for()
    page.click("#expAll")
    assert page.locator(".onode", has_text="Platform Reliability").count() == 0
    page.context.close()


# 4. 조직개편 Excel 업로드 -> 검증 -> 승인 -> 전후 비교
def test_4_org_excel(browser, base, tmp_path):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "reorg"
    ws.append(["작업", "효력일", "조직코드", "조직명", "상위조직", "조직유형", "사번", "직무", "비고"])
    ws.append(["명칭변경", "2026-12-14", "SWQ", "Software Quality", "", "", "", "", ""])
    ws.append(["신설", "2026-12-14", "", "AI Compiler", "AI", "팀", "", "", ""])
    f = tmp_path / "reorg.xlsx"
    wb.save(f)
    page = login(browser, base, "hrops")
    page.goto(base + "/org.html")
    page.click("#xlBtn")
    page.set_input_files(".modal [data-file]", str(f))
    page.click(".modal [data-up]")
    page.locator(".modal .okmsg", has_text="검증 통과").wait_for()
    shot(page, "09_excel_reorg_validated")
    page.click(".modal [data-submit]")
    page.locator(".toast", has_text="결재 요청").wait_for()
    page.context.close()
    approve_all(browser, base, "2026-12-14")
    page = login(browser, base, "hradmin")
    page.goto(base + "/org.html")
    page.click("#cmpBtn")
    page.fill(".modal input[name=from]", "2026-12-13")
    page.fill(".modal input[name=to]", "2026-12-14")
    page.click(".modal [data-ok]")
    page.locator(".modal td", has_text="Software Quality").wait_for()
    assert page.locator(".modal .tag", has_text="신설").count() >= 1
    shot(page, "10_org_compare")
    page.context.close()


# 5. 퇴사 처리 -> 재직자 제외 -> 퇴사자 목록·이력 확인 (+ 퇴사면담)
def test_5_exit(browser, base):
    page = login(browser, base, "hrops")
    page.goto(f"{base}/employee.html?id=NX0030")
    page.click(".card-head [data-act=exit]")
    m = page.locator(".modal")
    m.locator("input[name=notice_date]").fill("2026-11-20")
    m.locator("input[name=exit_date]").fill(TODAY)
    m.locator("select[name=exit_type]").select_option("Voluntary")
    m.locator("select[name=exit_reason]").select_option("Career opportunity")
    m.locator("[data-pv]").click()
    m.locator("[data-impact] .okmsg").wait_for()
    shot(page, "11_exit_preview")
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="결재 요청").wait_for()
    page.context.close()
    approve_all(browser, base, "NX0030 퇴사")
    page = login(browser, base, "hradmin")
    page.goto(base + "/employees.html?q=NX0030")
    page.locator(".empty, tbody tr").first.wait_for()
    assert page.locator("tbody tr").count() == 0
    page.goto(base + "/lifecycle.html?tab=exit")
    page.locator("#g td", has_text="NX0030").first.wait_for()      # listed under leavers
    page.goto(f"{base}/employee.html?id=NX0030&tab=exits")
    page.locator("[data-iv]").click()
    m = page.locator(".modal")
    m.locator("select[name=status]").select_option("CONDUCTED")
    m.locator("input[name=interview_date]").fill(TODAY)
    m.locator("select[name=primary_reason]").select_option("GROWTH")
    m.locator("[data-sec=COMP]").check()
    m.locator("textarea[name=stated_reason]").fill("더 큰 역할을 원함 (가상)")
    m.locator("select[name=regrettable]").select_option("1")
    m.locator("[data-ok]").click()
    page.wait_for_load_state("load")
    page.locator("#tab", has_text="더 큰 역할을 원함").wait_for()
    shot(page, "12_exit_interview")
    page.goto(f"{base}/employee.html?id=NX0030&tab=history")
    page.locator("#tab tbody tr").first.wait_for()                         # history kept
    page.context.close()
    page = login(browser, base, "hrops")
    page.goto(f"{base}/employee.html?id=NX0030&tab=exits")
    page.get_by_text("면담 원문은 HR 관리자만").wait_for()
    assert page.locator("text=더 큰 역할을 원함").count() == 0
    page.context.close()


# 6. 보상 변경 -> 변경 전후 이력
def test_6_comp(browser, base):
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id=NX0028&tab=comp")
    page.click(".card-head [data-act=comp]")
    m = page.locator(".modal")
    m.locator("input[name=effective_date]").fill(TODAY)
    m.locator("input[name=annual_base]").fill("99000000")
    m.locator("[data-ctype=ADHOC]").check()
    m.locator("[data-ok]").click()
    page.locator(".toast", has_text="결재 요청").wait_for()
    page.context.close()
    approve_all(browser, base, "NX0028 보상 변경")
    page = login(browser, base, "comphr")
    page.goto(f"{base}/employee.html?id=NX0028&tab=comp")
    page.locator("#tab td", has_text="99,000,000").first.wait_for()
    page.locator("#tab td", has_text=TODAY).first.wait_for()               # dated history row
    shot(page, "13_comp_history")
    page.context.close()


# 7. 특허 등록 -> 공동발명자 -> 인사기록카드
def test_7_patent(browser, base):
    page = login(browser, base, "hrops")
    page.goto(f"{base}/employee.html?id=NX0028&tab=perf")
    page.click("#addPatent")
    m = page.locator(".modal")
    m.locator("input[name=title]").fill("가상 검증 가속 방법 (브라우저)")
    m.locator("select[name=jurisdiction]").select_option("KR")
    m.locator("input[name=filed_date]").fill("2026-11-02")
    pick(page, ".modal", "inv", "NX0025")
    assert m.locator(".chip").count() == 2
    m.locator("[data-ok]").click()
    page.wait_for_load_state("load")
    page.goto(f"{base}/employee.html?id=NX0025&tab=perf")
    page.locator("#tab td", has_text="가상 검증 가속 방법").wait_for()
    shot(page, "14_patent_coinventor")
    page.context.close()


# 8. 재직·경력증명서 발급 -> PDF
def test_8_certificates(browser, base):
    page = login(browser, base, "employee")
    shot(page, "15_employee_home")
    page.click(".card-head [data-act=cert]")
    page.fill(".modal input[name=purpose]", "은행 제출")
    page.click(".modal [data-ok]")
    page.locator(".toast", has_text="신청했습니다").wait_for()
    page.context.close()
    page = login(browser, base, "hradmin")
    page.goto(f"{base}/employee.html?id=NX0030&tab=cert")
    page.click("#tab [data-act=cert]")
    page.select_option(".modal select[name=type]", "CAREER")
    page.fill(".modal input[name=purpose]", "이직 제출")
    page.click(".modal [data-ok]")
    page.locator(".toast", has_text="신청했습니다").wait_for()
    page.context.close()
    page = login(browser, base, "hrops")
    page.goto(base + "/certificates.html")
    for _ in range(2):
        page.locator("#req button[data-a='1']").first.click()
        page.wait_for_timeout(600)
    links = page.locator("#led a", has_text="PDF")
    links.first.wait_for()
    assert links.count() >= 2
    for i in range(2):
        r = page.request.get(base + links.nth(i).get_attribute("href"))
        assert r.status == 200 and r.headers["content-type"] == "application/pdf" and r.body()[:4] == b"%PDF"
    shot(page, "16_cert_ledger")
    page.context.close()


# 9. 인사 데이터 변경 후 분석 스냅샷 갱신
def test_9_analytics_refresh(browser, base):
    page = login(browser, base, "hradmin")
    before = page.request.get(base + "/api/analytics/latest").json()["run_id"]
    page.goto(base + "/analytics.html")
    page.click("#pub")
    page.wait_for_load_state("load")
    page.wait_for_timeout(1500)
    after = page.request.get(base + "/api/analytics/latest").json()
    assert after["run_id"] != before and after["status"] == "PUBLISHED"
    live = page.request.get(base + "/api/employees?limit=1").json()["total"]
    assert after["payload"]["overview"]["headcount"] == live
    page.goto(base + "/summary.html")
    page.locator(".kpi b").first.wait_for()
    shot(page, "17_summary")
    page.goto(base + "/attrition.html")
    page.get_by_text("연도별 퇴사율").wait_for()
    page.locator("#cy canvas").wait_for()
    page.wait_for_timeout(1500)                                            # let chart animation settle
    shot(page, "18_attrition")
    page.context.close()


# 10. 권한 없는 정보·업무 서버 차단
def test_10_server_blocks(browser, base):
    page = login(browser, base, "employee")
    assert page.request.get(base + "/api/employees/NX0028").status == 403
    assert page.request.get(base + "/api/employees").status == 403
    assert page.request.post(base + "/api/corehr/requests", data={"type": "TERMINATE", "payload": {}}, headers={"X-Requested-With": "nexora"}).status == 403
    page.goto(base + "/employee.html?id=NX0028")
    page.locator(".errbox").wait_for()
    page.context.close()
    page = login(browser, base, "manager")
    page.goto(base + "/hire.html")
    page.get_by_text("신규 직원 등록 권한이 없습니다").wait_for()
    assert page.request.put(base + "/api/employees/NX0012/basic", data={"name_en": "x"}, headers={"X-Requested-With": "nexora"}).status == 403
    page.context.close()
    page = login(browser, base, "exec")
    assert page.url.endswith("/index.html")                             # executives land on the Executive Dashboard (C1)
    page.get_by_role("heading", name="Executive Dashboard").wait_for()
    page.get_by_text("월간 총인건비 (추정)").wait_for()
    assert page.locator("nav.side a", has_text="HR Workspace").count() == 0  # no directory permission -> no workspace menu
    page.context.close()


def test_zz_no_js_errors():
    assert ERRORS == [], ERRORS
