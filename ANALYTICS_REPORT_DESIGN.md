# Phase 6–9 설계안: 인건비 분석 · 예측 · Executive Report · 주간 이메일

이 문서는 Phase 6~9를 구현하기 전에 정한 데이터 구조, 계산 규칙, API입니다. 모든 데이터는 합성 데이터이며, 법률·회계 적합성은 주장하지 않습니다.

## 1. 원칙
- **실제 확정 인건비와 연봉 기반 추정 인건비를 섞지 않습니다.** 화면과 API에 `basis`(ACTUAL / ESTIMATE)를 항상 함께 표시합니다.
- **고정 OT는 따로 더하지 않습니다.** 기본연봉에 이미 주 12시간분 고정 OT가 들어 있습니다(`app_settings.base_includes_fixed_ot_hours_per_week`). `attendance_monthly.overtime_hours`는 인건비에 더하지 않습니다. 수당(`allowances.monthly_amount`, 기본연봉과 별도 항목)은 "수당" 계열로 따로 더합니다. 단, 연장·OT 성격 항목(유형에 'OT'·'연장' 포함)은 고정 OT와 겹치므로 제외하고, 제외 건수를 표시합니다(현재 0건).
- **과거 인건비는 그 달 말일 기준 소속으로 집계합니다.** `assignments`(PRIMARY, valid_from/to)와 그 시점의 조직 트리(`organizations` 유효기간)를 사용합니다.
- **소규모 집단은 숨깁니다.** 개인을 알아볼 수 있으므로 n < 5(`min_group_size_sensitive`) 집단의 금액은 표시하지 않습니다. 합계 행에는 포함합니다.
- **예측 수치는 검증 가능한 계산식으로만 냅니다.** AI는 해석, 원인 가설, 리스크·대응 제안만 합니다. AI에는 집계값만 보내고 개인 급여는 보내지 않습니다. AI가 낸 숫자는 원본 수치와 대조해서 일치할 때만 표시합니다(기존 `insight.py` 방식).
- **권한은 바꾸지 않습니다.** 인건비는 `analytics.comp`, 인력 지표는 `analytics` 권한 그대로입니다.

## 2. 지표별 산출 가능 여부
| 지표 | 상태 | 근거 |
|---|---|---|
| 월별 총인건비 (추정) · 연간 누적 | **지금 가능** | `compensation_history` 월말 유효 행 × 월말 환율 |
| 1인당 평균 · 중앙값 | 지금 가능 | 위와 같음 (재직자 기준) |
| 본부·그룹·팀별 총액·평균 | 지금 가능 (팀은 n<5 숨김) | `assignments` + 조직 유효기간 |
| 경력연차 · 근속연수별 | 지금 가능 | `seed_employee_snapshot.prior_experience_months` + 근속 / `employment_spells` |
| 직군 · 직책 · 학력별 | 지금 가능 | `organizations.function`(직군 매핑은 `workforce.py`) · `org_leadership`/position · `education` 최고학력 |
| 평가등급별 보상·인상률 | 지금 가능 | 확정 평가 × **같은 해 라운드에 명시적으로 연결된** 보상 변경만 (인접 연도로 자동 연결하지 않음) |
| 전월·전년 대비, 변화 요인 분해 | 지금 가능 | 월말 스냅샷 차이를 입사·퇴사·이동·인상으로 분해 (3-4) |
| **실제 확정 인건비** | **데이터 필요** | 급여 지급 테이블이 없음 → `payroll_monthly` 가져오기 (4장) |
| **예산 대비 실적** | **데이터 필요** | 인건비 예산 테이블이 없음 (`salary_rounds.budget_krw`는 인상 재원일 뿐) → `labor_budget` |
| 채용 예정 반영 예상 인건비 | 지금 가능 (추정) | `requisitions.annual_base_budget_krw` + `target_start_date` / `planned_events` |
| 상태의 주간 비교 (TO 병목 등) | **앞으로 쌓아야 함** | `req_status_events` 0행 → 보고서 스냅샷을 매주 저장해 비교 |

## 3. 산출 공식
1. **월 추정 인건비** = Σ재직자 (annual_base + annual_pbb_target) / 12 × 그 달 말일 유효 환율(KRW 기준)
   - 재직자 = 월말에 `employment_spells`가 유효한 사람입니다. 휴직자는 포함하고, `basis_note`에 휴직 인원을 표기합니다.
   - PBB 실지급(`bonus_payments`)은 **추정치에 넣지 않습니다.** 별도로 "PBB 지급 실적" 계열로 표시합니다.
   - 겸직(CONCURRENT)은 소속 집계에 쓰지 않습니다. PRIMARY만 사용합니다.
2. **평균·중앙값:** 월말 재직자 1인당 연환산(base + PBB 목표) 금액을 KRW로 바꿔 계산합니다. 중앙값은 n ≥ 5일 때만 표시합니다.
3. **구간 정의**
   - 경력연차 = (입사 전 경력개월 + 근속개월) / 12, 구간 0–3 / 3–7 / 7–12 / 12–20 / 20+
   - 근속연수 구간: <1 / 1–2 / 2–3 / 3–5 / 5+
   - 직책: 조직장(org_leadership 유효) / 구성원
4. **변화 요인 분해 (월 t−1 → t):**
   - 입사: t에 새로 들어온 사람의 금액
   - 퇴사: t−1에 있다가 빠진 사람의 금액 (음수)
   - 인상: 두 달 모두 재직한 사람의 금액 차이. 환율 변동분은 따로 구분합니다.
   - 조직 이동은 전체 합계에는 영향이 없고, 조직별 화면에서만 전입·전출로 나타납니다.
5. **예산 대비 실적:** 예산(`labor_budget`, 버전 지정) − 추정 또는 실적. basis를 반드시 표시합니다.
6. **채용 반영 예상 인건비:** 월 t 추정 + Σ(오픈 TO의 annual_base_budget_krw / 12, target_start_date ≤ t). 시나리오별 충원 확률은 5장 참고.

## 4. 추가 데이터 (마이그레이션 0019 예정 — 기존 테이블·시드는 변경 없음)
| 테이블 | 용도 | 주요 컬럼 |
|---|---|---|
| `payroll_monthly` | 실제 지급 인건비 (Excel 가져오기, 제한 데이터) | month, employee_id, gross_krw, items_json, source_file_hash, imported_by — 화면·API에는 **집계만** 노출 |
| `labor_budget` | 인건비 예산 | budget_version, year, month, org_id(NULL=전사), amount_krw, approved_by |
| `report_runs` | 보고서 기준일별 고정 스냅샷 (웹·이메일 수치 일치) | run_id, kind='EXEC_WEEKLY', as_of_date, payload_json, sha256, created_at |
| `email_recipients` | 수신자 | recipient_id, user_id 또는 email, active, valid_from/to |
| `email_schedules` | 발송 요일·시간 | kind, weekday, hhmm, tz, enabled |
| `email_send_log` | 발송 이력 | run_id, recipient_id, status(DRY_RUN/SENT/FAILED), error, sent_at, **UNIQUE(run_id, recipient_id)** = 중복 발송 방지 |

데모 DB에는 `payroll_monthly`와 `labor_budget`을 **넣지 않습니다.** 합성 실적을 만들면 "실제"로 오해할 수 있어서, 화면에는 "실적 데이터 없음 — 가져오기 필요"를 표시합니다.

## 5. 예측·시뮬레이션 (Phase 7)
- **인원:** 기존 `forecast.py` 산식 ("확정 인원 + 월평균 입사·퇴사")을 그대로 씁니다. 3·6·12개월이고, 백테스트 MAE도 기존과 같습니다.
- **시나리오** (임의 계수 대신 과거 분포에서 가져옴):
  - 기준: 최근 12개월 평균 입사·퇴사율
  - 낙관: 과거 24개월의 월별 입사율 75분위 + 퇴사율 25분위
  - 보수: 그 반대
  - 화면에 각 값과 산출 근거를 표시합니다.
- **인건비 전망:** 인원 시나리오 × 현재 1인당 평균, TO 예산 반영, 인상률 가정(사용자 입력, 기본값 없음 → "가정 입력 필요").
- **예산 초과 가능성:** 예산 데이터가 있을 때만 시나리오별 누적 초과 월을 표시합니다. 확률은 주장하지 않습니다.
- **AI 해석:** `/api/analytics/insights/ai` 방식을 확장합니다. 보내는 것은 집계 JSON뿐입니다. 응답의 숫자는 원본과 대조하고, 감사 로그에 남기며, 서버 키(`ANTHROPIC_API_KEY`)가 없으면 규칙 기반 문장만 보여 줍니다.

## 6. API
| 엔드포인트 | 권한 | 응답 |
|---|---|---|
| `GET /api/analytics/laborcost?from=YYYY-MM&to=&by=org\|function\|position\|degree\|exp\|tenure\|grade&level=division\|group\|team` | analytics.comp | 월별 행, basis, 숨김 처리 표시 |
| `GET /api/analytics/laborcost/cross?row=&col=&month=` | analytics.comp | 교차표 (n<5 셀 숨김) |
| `GET /api/analytics/laborcost/bridge?month=` | analytics.comp | 변화 요인 분해 |
| `GET /api/analytics/scenarios?horizon=3\|6\|12&raise_pct=` | analytics (+comp: 금액) | 3개 시나리오 × 인원·인건비 |
| `GET /api/exec/dashboard?as_of=` | analytics | Executive Dashboard 블록 (Phase 3 홈과 같은 집계 함수) |
| `POST /api/reports/exec/runs` · `GET /api/reports/exec/runs/{id}` | analytics | 기준일 스냅샷 생성·조회 |
| `GET /api/reports/exec/runs/{id}/email` | analytics | 이메일 HTML 미리보기 (같은 스냅샷 사용) |
| `POST /api/reports/exec/runs/{id}/send?dry_run=1` | HR_LEAD | 발송 기록 (데모는 dry-run만) |

## 7. Executive Dashboard와 보고서의 관계
- **집계 함수는 하나(`exec_dashboard(conn, as_of)`)입니다.** 홈 화면은 실시간으로 그리고, 보고서는 그 결과를 `report_runs`에 고정합니다. 이메일은 고정된 스냅샷만 렌더링하므로 웹과 이메일 수치가 같습니다.
- **전주 대비:** 직전 스냅샷과의 차이입니다. 첫 주에는 "비교 기준 없음"으로 표시합니다.

```
[Executive Dashboard / Report]                                    기준일 · 스냅샷 ID · 합성 데이터
[재직 | 12개월 입사/퇴사 | 퇴사율 | 월 인건비(추정) | 1인당 평균 | 오픈 TO]   ← 각 카드에 전주 대비
[인력·인건비 추이 (실적=실선, 전망=점선, 시나리오 밴드)] [조직별 인원·인건비 (본부)]
[채용 진행·병목 (단계별 체류)] [입퇴사 (월별)] [평가·보상 진행 (완료율·라운드 상태)]
[주요 인사 변화 30일] [주요 일정] [리스크·검토 사항 (근거 링크)] [AI 요약 (키 있을 때)]
```
```
[People Analytics › 인건비]
기간 [from~to]  기준 [본부|그룹|팀|직군|직책|학력|경력|근속|등급]  교차 [없음|…]  basis: 추정 (실적 없음)
[월 총액 · 연 누적 · 1인당 평균 · 중앙값 · 전월 대비 · 전년 대비]
[월별 추이 막대 + 누적 선]  [변화 요인 분해 (입사·퇴사·인상·환율)]
[그룹별 표: 인원 · 총액 · 평균 · 중앙값 · 전년 대비]  ← 숨김 셀은 "n<5"
```

## 8. 주간 이메일 (Phase 9) — 발송 기술은 W8 수업 후 결정
- 발송부는 인터페이스(`send(run, recipient) -> status`)로 분리하고, 지금은 `DryRunSender`만 구현합니다. 발송 기록만 남기고 실제로 보내지는 않습니다.
- 스케줄은 회사 서버의 cron이나 작업 스케줄러가 `POST …/runs` → `send`를 호출하는 방식입니다. Vercel은 조회 전용이고 파일시스템이 일시적이라 발송 주체로 쓰지 않습니다.
- 본문에는 집계 지표만 넣습니다. 개인 이름·급여는 넣지 않고, 웹 보고서 링크를 붙입니다(로그인 필요).

## 9. 기존 기능 영향과 한계
- `comptrack`(연도별 run-rate)은 월별 인건비와 겹칩니다. 인건비 탭으로 합치되 연도별 표는 유지합니다. `forecast`·`hcpace`·`orgsize`는 예측 탭으로 묶고, 계산 모듈은 그대로 씁니다.
- 팀 단위는 대부분 n<5라 금액이 숨겨집니다. 본부·그룹 단위가 실질적인 분석 단위입니다.
- "실제 인건비"와 "예산 대비"는 회사 데이터가 들어오기 전까지 빈 상태로 둡니다(데모 한계).

## 10. 단계
| Phase | 구현 | 비고 (2026-12-19 상태) |
|---|---|---|
| 6 | 월별 인건비 추정 엔진 + 인건비 API(by/cross/bridge) + PA 인건비 탭 | 완료 (13ab45a) |
| 7 | 시나리오 API + 실적·전망 통합 차트 + AI 해석 확장 | 완료 — 시나리오는 입사율·퇴사율 백분위 경로 |
| 8 | `exec_dashboard` 공통 함수 + `report_runs` + 보고서 페이지 | 완료 — 홈이 서버 집계(`/api/exec/dashboard`)로 전환, 0019 |
| 9 | 수신자·스케줄·발송 이력 + 미리보기 + dry-run | 완료 (dry-run만) — 실제 발송은 W8 이후 |
