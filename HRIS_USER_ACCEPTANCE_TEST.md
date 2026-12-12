# HRIS_USER_ACCEPTANCE_TEST — Synthetic V2 demo

## Start
```powershell
.\.venv\Scripts\python.exe -m app.cli all --profile synthetic_v2 --reset      # rebuild the V2 demo DB (does not touch var/hris.db)
$env:HRIS_DB="var/hris_synthetic_v2.db"; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8001
```
- V2: http://127.0.0.1:8001 (the "Synthetic V2 데모 DB" badge is shown at the top). Baseline: http://127.0.0.1:8000
- Logins: hradmin, hrops, comphr, recruiter, manager, employee, exec / password `nexora-demo`

## Representative employees (V2)
| Case | ID · Name | Where to look |
|---|---|---|
| PhD researcher | NX0004 오민지 (also 전문연구요원) | 학력·경력, 기타 |
| Postdoc-to-hire | NX0007 황하린 (left the company) | 학력·경력: 3 degrees, labs and advisors (가상), DGIST postdoc |
| New master's | NX0025 안수빈 | 학력·경력: "석사 신입" |
| Senior leader | NX0002 강도윤 (CTO) | 조직도, 기본정보 |
| US employee | NX0011 정준혁 | 기본정보 (US), Hiring Manager of RQ0060 |
| On leave | NX0117 윤현서 (parental, return 2027-02-22) · NX0030 Ananya Nair (medical) | 인사이력; still counted in active HC |
| Returned from leave | NX0141 Ananya Mehta (returned 2025-06-08) | 인사이력 |
| High performer | NX0006 Emily Nguyen (S grade) | 평가·성과 |
| Ad-hoc raise | NX0015 David Lee | 보상 history, change reason |
| Award | NX0068 권서진 (업무 개선상) | 기타 인사기록 |
| Discipline | NX0057 · NX0151 (under appeal, excluded from confirmed) | 기타 인사기록 |
| Org mover | NX0150 오서연 | 인사이력 |
| Early leaver | NX0005 황유나 (2022-11 → 2023-08) | 인사이력, 퇴사 분석 |
| Headhunted early leaver | NX0008 한소연 — partial refund confirmed 13,532,400; NX0046 한도윤 — under review | 채용 이력 tab; 채용 관리 → 채널 및 비용 → 조기퇴사 환급 |
| Offer accepted, then did not join | RQ0060 (OF-CA-V2-016, 회사·사업 우려), RQ0202, RQ0182 | 채용 TO detail |

## Scenarios (expected result)
1. **360 modal** — 임직원 관리 → search "Harin" → click a row. The modal opens, the list stays behind, and the URL gets `emp=`. Check 전체 화면 / 새 창 / ESC. Reloading the URL reopens the modal.
2. **Org chart** — drag empty space (the view pans, nothing is selected), wheel (zoom), 중앙 정렬, 화면 맞춤. Click a node to open its detail and expand it; click a member to open the 360 modal.
3. **Education and career** — NX0007 학력·경력: schools, departments, labs and advisors (가상), prior employer, duties, the "박사후 연구원 출신" label.
4. **Headhunting refund** — NX0008 채용 이력: contract VC-AG1-2022, 18% of base, 3-month guarantee, bands, estimated vs confirmed refund, net cost 5,799,600.
5. **HR confirmation** (recruiter) — 홈 "헤드헌팅 환급 확인 1건" → 처리 → NX0046 HR 확정. A status and a note are required; the amount cannot exceed the fee. Afterwards the status is confirmed, net cost drops, and the home item disappears.
6. **TO / recruiting** — RQ0060: HM 정준혁, purpose, interviewer stages, no-show offer. 채용 분석: no-show count and recorded bottlenecks.
7. **Workforce dashboard** — People Analytics 요약 → 인력 구성: total 180, on leave 4 included; with HW R&D Group selected, the numbers recompute for the subtree. Gender shows 미확인 (no field in the DB).
8. **Permissions** — employee: refunds API returns 403, and other employees' cards are not accessible. manager: no birth date or mobile number on cards.

## Automated
```powershell
.\.venv\Scripts\python.exe -m pytest -q tests                                        # API
$env:HRIS_BROWSER_TESTS=1; .\.venv\Scripts\python.exe -m pytest -q tests/browser    # browser (real Chrome)
.\.venv\Scripts\python.exe -m app.cli verify --profile synthetic_v2 --db var/hris_synthetic_v2.db
```
