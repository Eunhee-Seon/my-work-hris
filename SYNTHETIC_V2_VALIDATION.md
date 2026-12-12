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
