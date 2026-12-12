# SYNTHETIC_V2_VALIDATION — as of 2026-12-12

Path checked: Excel/CSV → SQLite → SQL → API → screen. Baseline expected values are unchanged. V2 expected values live separately in `verify/synthetic_v2.py` and `tests/test_synthetic_v2_api.py`.

## Results
| Check | Baseline profile | V2 profile |
|---|---|---|
| Manifest (77 entries), baseline CSV byte-identity | OK | OK |
| Quality rules (56) | FAIL 0 / WARN 3 | FAIL 0 / WARN 1 (visa) |
| Reference comparison (622 metrics) | 0 mismatches | 10 mismatches = intended `on_leave` changes, each re-derived from CSV |
| `verify_synthetic_v2` (80 checks) | — | 0 failed |
| API tests | 92 pass (87 baseline + 5 V2 at first run; 6 V2 now) | see test run |
| Browser tests (Playwright, real Chrome) | 38 existing | 8 V2 scenarios |

V2 check areas: invariant 13 · baseline 11 · recruit 16 · perf 9 · view 7 · education 6 · career 5 · comp 5 · exit 4 · org 2 · privacy 2.

## Invariants (V2)
Total 225 · active 180 (KR 144 / US 36) · exits 45 · on leave 4 (counted in the 180) · approved TOs 41 (2027-Q1-41).

## Education / career realism (§4)
- Research staff (Tech) with a master's or PhD: 111/141 = 78.7% (≥ 70%).
- 105 of 161 people with several degrees studied at different schools.
- Checks: degree order, no career after hire, no career overlap, highest degree = detail row, experience at hire ≤ total.
- Prior employers are a mix of large firms, startups and SMBs (about 30% small or fictional firms). All career histories are fictional; no real person's information is used.

## Definitions to note
1. Confirmed discipline = stage CONFIRMED and appeal not `FILED` (NX0151 is under appeal).
2. Hire cost is blank when there is no hiring record (founders NX0001–3).
3. Estimated refund = contract band on calendar months from the hire date; the band upper bound and the guarantee end are exclusive. The estimate is for review only and never reduces net cost.
4. Workforce dashboard: distinct employee IDs, on-leave counted as active, org filter = the org and all its sub-orgs. Gender is not in the DB → 미확인. Age is available only in V2 (birth dates); groups under 5 people are suppressed.

## Limitations
- Full, replacement and excluded refund outcomes appear only in fixtures. Loaded cases are 1 partial, 1 under review, and the rest outside the guarantee.
- Education and career details are shown in the UI but cannot be edited there (they are base records).
- Not loaded: `review_views`, `refund_test_fixtures`, `recruiting_funnel`, `validation_results` (verification references only).

## 데이터 현실성 메모 (미수정 · 2026-12-12 기록)

요약 화면 디자인 개선 중 확인된 항목. 수치는 2026-12-12 기준 재직 180명. 수정 여부는 별도 결정.

| 항목 | 현재 데이터 | 의견 |
|---|---|---|
| 성별 | ~~여성 91 · 남성 89 (50.6%)~~ → **반영됨**: 오버레이를 남성 약 80% 목표로 재생성 (225명 중 F 45 · M 180). 여성형 이름 일부가 M으로 표시됨 (basis RATIO_ADJUSTED) | 반도체 R&D 기준 남성 약 80% (사용자 결정) |
| 기본연봉 | KRW 144명 중 1억 이상 77명 (53%), 평균 1.03억, 범위 0.52억~2.13억 · USD 36명 평균 $103k | 억대 연봉자 비중은 이미 높음. 체감과 다른 부분(직급·직무별 분포 등) 확인 필요 |
| 연봉 인상률 | 변경 이력 214건, 평균 6.4% (PERF_MERIT 136건) | 데이터는 있음. HR_ADMIN(공개 데모 기본 계정)은 보상 권한이 없어 화면에 표시되지 않음 → comphr 계정으로 확인 |
| 신입 입사 | 1명 (0.6%) | 경력 위주로 생성됨 |
| 평균 근속 | 1.6년 | 2022년 설립 회사라 구조적으로 짧음 |
