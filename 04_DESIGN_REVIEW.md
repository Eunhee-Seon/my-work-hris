# 04 · 구현 전 설계 검토 (Phase 0 사전 검토)
2026-12-12 · 근거: README / 01~03 / IMPLEMENTATION_PROMPT / BASELINE_README, CSV 41개 헤더·값 전수 확인, 기존 스크립트 재실행 결과

> 이 문서는 구현 전 검토 기록이다. 원본 `data/`, `data_extension/` 은 수정하지 않았다. `build_snapshot.py`, `verify_extension.py` 를 재실행해 `output/*.json` 이 다시 생성되었으며 내용은 기존과 동일하다(줄바꿈만 차이).

---

## 1. 기존 수치 재현 결과

| 항목 | 기대값 | 재현값 | 비고 |
|---|---|---|---|
| 연말 HC 2022/23/24/25 | 22/50/80/120 | 22/50/80/120 | 월말 기준 `hire<=d<exit` |
| 기준일 HC (2026-12-12) | 180 | 180 | KR 144 / US 36 |
| 퇴사자 | 45 | 45 | employees.exit_date = terminations.exit_date 45건 일치 |
| 옵션 보유 현직자 | 120 | 120 | Active grant, 1인 1grant |
| 2027-Q1 TO | 41 | 41 | Accepted 7 / Offer 6 / Interview 15 / Sourcing 13 |
| 확정 HC 전망 | 183 | 183 | 180 + 7 − 4 |
| 기대 HC | 194.1 | 194.1 | 0.65×6 + 0.35×15 + 0.15×13 = 11.1 |
| 전량 충원 | 217 | 217 | |
| Python ↔ SQL | 63/63 | 63/63 | HC·Base run-rate·TO만 대상 |
| 품질 규칙 | 10 PASS | 10 PASS | 변형 fixture(Q01–Q08)는 **미실행** |
| 확장 검증 | 39/39 | 39/39 | |

**결론: 기존 시드 기준선은 재현된다. 이후 DB 엔진은 이 표의 값을 회귀 테스트 기준(golden)으로 고정한다.**

---

## 2. 핵심 데이터 관계 검증 (기존 19개 CSV)

추가 프로브로 확인한 결과, 기본 시드는 내부 정합성이 높다.

| 검사 | 결과 |
|---|---|
| employment_status ↔ hire/exit 날짜 | 불일치 0 |
| 현직자 current_org_id / job_title ↔ 유효 PRIMARY assignment | 불일치 0 |
| 퇴사자 마지막 PRIMARY·보상 구간 valid_to = exit_date | 45/45 일치 |
| 최초 assignment·보상 시작일 = hire_date | 225/225 |
| PRIMARY 구간 공백/중첩, 보상 구간 공백/중첩 | 0 |
| transfer_events 36 ↔ 'Organization transfer' assignment 36 (전일/당일 조직) | 완전 일치 |
| CONCURRENT 8건 ↔ org_leadership | 모두 대응 (Group Lead 겸직, allocation 0%) |
| 현재 position ↔ 현재 org_leadership | 불일치 0 |
| 보상 통화 ↔ 근무국가, KRW 환산 | 불일치 0 |
| 스톡 vested_shares_at_cutoff | `floor(부여×경과월/48)`, cliff 12, 퇴사자는 퇴사일 기준 — 공식 재현 0 불일치 |
| requisition ↔ filled 직원(입사일·국가·최초조직) | 불일치 0, 중복 충원 0. 창업 3인(NX0001–3)만 TO 없음 |
| candidate current_stage ↔ 마지막 stage event | 불일치 0, Joined 222 = Filled 222 |
| 7개 Accepted TO ↔ planned_events 7건 | requisition_id로 1:1 |
| 학력 개월 합계 ↔ education_months | 불일치 0 |

---

## 3. 데이터 계약 불일치 · 한계 (조치 필요)

### 3-A. 이력 모델 부재 (설계상 이미 인정, 구현 시 반드시 처리)
| # | 항목 | 현재 상태 | 영향 | 제안 |
|---|---|---|---|---|
| A1 | **직책(position) 이력** | employees.position은 현재값 스냅샷. assignments.job_title은 36건 이동 중 한 번도 변하지 않음(승진 0) | 경력증명서·과거 조직도의 직책을 알 수 없음 | `position_history` 신설. org_leadership 구간은 확정값, 그 외 기간은 `UNVERIFIED`로 시드. 추정 금지 |
| A2 | **보고선** | manager_id 없음. org_leadership만 존재 | 과거 리포팅 라인 미확정 | 보고선은 저장하지 않고 **파생**: 본인 PRIMARY 조직의 유효 리더, 본인이 리더면 상위 조직 리더. 리더 공백이면 `UNKNOWN` |
| A3 | **리더 공백 기간** | 33개 조직 중 27개가 신설일 < 첫 리더일 (예: HR 2022-01-01 → 2024-09-02, BD → 2025-01-20) | 해당 기간 조직도·보고선 공백 | 공백을 현 리더로 채우지 않고 "리더 미확인" 표시 (설계 원칙 그대로) |
| A4 | **법인/근무국가/오피스 이력** | work_country·office 정적 | 과거 국가별 HC는 현재 국가로 소급 | `work_location_history` 신설, 시드는 입사일부터 1구간 + `source=SEED_STATIC_ASSUMPTION` |
| A5 | **조직 이력** | organization_history = organizations 단순 복사(개편·명칭변경 0, valid_to 전부 공란) | 과거 조직도 = 신설 시점 기준 트리 | history를 명칭/부모의 SSOT로 두되, 현재 데이터로는 "개편 없음" 가정임을 표시 |
| A6 | **재입사** | employees 1행 = 1 재직기간 | 재입사 불가 | `employment_spells`를 지금 도입(시드는 1:1). employees.hire/exit는 파생 캐시로 격하 |
| A7 | **휴직** | 12건 전부 `Returned`, 기준일 휴직자 0 | "휴직자는 HC 포함" 규칙이 실데이터로 검증 불가 | planned_return / actual_return 분리, 테스트용 fixture DB에 현재 휴직자 주입 |

### 3-B. 확장 시드(data_extension) 품질 이슈
| # | 이슈 | 수치 | 제안 |
|---|---|---|---|
| B1 | **근태 ↔ 휴직 불일치** | 휴직이 걸친 41개 월 중 40개월이 leave_days 0–2 (예: NX0147 2025-07 휴직 23일인데 leave_days 2) | 근태를 휴직 이력으로 재생성할지 결정 필요. 결정 전엔 품질 규칙 WARN으로 노출 |
| B2 | **퇴사 후 성과급 지급** | 9건 (예: NX0006 2023-03-26 퇴사, 2023-03-31 지급) | 정책 결정: 전년도 성과분 퇴사 후 지급 허용 여부 |
| B3 | **status 컬럼에 출처값** | bonus/certification/military `status=SYNTHETIC` | DB에서 `status`(업무 상태)와 `data_source`(출처) 분리 |
| B4 | 전문연구요원 시작일 | 12명 전원 2024-01-01 (입사 2022~23) | 생성 로직 인공물. 가상값임을 표시, 법적 계산 미구현 유지 |
| B5 | 2026 평가 | 162건 IN_REVIEW, 목표 actual 공란 | 정상(진행 중). 분포 집계 제외 대상 |
| B6 | 스킬 | 현재(또는 마지막) 조직 기준으로 생성 | 시점 정보 없음 → 현재 스냅샷으로만 표시 |
| B7 | 운영 테이블 8개 컬럼 부족 | certificate_requests에 승인자/검토시각/반려사유/겸직표시 옵션 없음, import_batches에 module/파일명/행수 없음, import_rows에 entity_key/action(NEW/UPDATE/SAME/ERROR)/payload 없음, hr_actions에 제목/생성시각 없음, role_assignments의 scope 형식 미정, **users 테이블 없음** | 빈 템플릿이므로 DB 마이그레이션에서 컬럼 추가 (CSV 헤더는 시드 호환용으로 유지) |

### 3-C. 기존 시드 표현상 주의점
| # | 항목 | 내용 |
|---|---|---|
| C1 | employees.as_of_date | 퇴사자는 exit_date와 동일 → "레코드 기준일" 메타데이터. DB 컬럼으로 쓰지 않음 |
| C2 | visa_type `N/A` 문자열 | 기존 Q07은 truthiness 검사라 비시민권자에게 `N/A`가 들어가도 통과. DB에서 NULL 정규화 + 규칙 강화 |
| C3 | Group Lead 소속 | 8명은 PRIMARY=팀, CONCURRENT=그룹. HC는 팀에 1회만 집계 (현재 구현 그대로 유지) |
| C4 | 채용 용어 | requisition `Sourcing` ↔ candidate `Applied` 13건. 퍼널 표시 시 용어 매핑표 필요 |
| C5 | 과거 TO 예산 | HIST 222건 annual_base_budget_krw=0 → 과거 예산 대비 분석 불가 |
| C6 | fx 환율 | 행마다 fx_to_krw=1400 저장 → `fx_rates(기준일, 통화)` 테이블로 분리, 원통화 금액이 원천 |
| C7 | vested_shares_at_cutoff | 캐시값. DB에서는 vesting 스케줄로 기준일 계산, 행사/취소는 stock_transactions 원장 |
| C8 | 기여도 분석 | 기존 엔진은 그룹별 순증감만 계산. 설계가 요구하는 입사/퇴사/이동 유입·유출 분해는 신규 구현 |
| C9 | ID 접두어 | training `TR-NX…` vs transfer `TR0001` 시각적 충돌. 기능 영향 없음, 화면 표기 시 테이블명 병기 |

---

## 4. 결정 사항 (2026-12-12 사용자 확인, DB `app_settings` source=USER_DECISION_2026-12-12)

| # | 주제 | 결정 | 반영 |
|---|---|---|---|
| D1 | 과거 직책 미상 구간 | **공란** 표시, 추정 금지. 직책 SSOT = org_leadership (팀원은 직책 없음=공란과 자연스럽게 일치) | `historical_position_display=BLANK` |
| D2 | 근태 | 근태 관리는 현재 범위 외(보상 연계 시 재검토). 시드는 조회 전용, 휴직 불일치는 WARN | `attendance_scope=READ_ONLY_SEED`, 규칙 ATTENDANCE_LEAVE_MISMATCH |
| D2' | 휴직 관리 | **필요**. 육아휴직 제도 변경·질병휴직 대응 → 휴직 유형 + **정책 버전(시행일)** 모델. 정책 파라미터는 HR 입력 전 NULL(법령값 임의 생성 금지) | `leave_types`, `leave_policies`, `leave_records` |
| D3 | 성과급 대상 | **성과연도 다음 해 1월 1일 재직자** 기준 산정. 시드 232건 전부 충족(퇴사 후 지급 9건은 모두 1/1 재직 → 정상). 반대 해석(성과연도 1/1)이면 109건 위반이라 배제 | `pbb_eligibility_rule`, 규칙 BONUS_ELIGIBILITY |
| D4 | 재직증명서 휴직자 | 발급 허용 | `employment_cert_allow_on_leave=1` |
| D5 | 재직증명서 기준일 | 과거 기준일 발급 불가, **발급일 기준**만 | `employment_cert_basis_date=ISSUE_DATE_ONLY` |
| D6 | 로컬 인증 | 역할별 데모 사용자 + scrypt 해시 + 서버 세션 쿠키 (Phase 1 구현) | `local_auth`, `users`/`sessions` 테이블 |
| D7 | 공개 배포 범위 | 집계 JSON + 정적 화면만, 원천 CSV/제한 데이터 제외 | Phase 6 |

### 추가로 확인할 점 (신규 발견)
- **NX0095 직책 충돌**: employees.csv는 `Group Lead`, org_leadership은 HR(TEAM 유형) `Team Lead`. HR은 group_code가 독자적인 팀이라 생긴 표기 차이로 보임. SSOT를 org_leadership으로 두었으므로 화면은 `Team Lead`. 규칙 SEED_POSITION_CONFLICT(WARN)로 노출.
- **README CSV 개수**: README는 확장 22개라고 하나 실제 23개(빈 템플릿 8개 포함).
- 성과급 **입사 연도 일할 계산 여부**는 시드에 없음(입사 90일 미만 평가 제외, 지급액은 목표×등급배수 전액). Phase 4에서 확인.

## 5. 기술 아키텍처 제안

### 환경 확인
Python 3.13.17 · 설치됨: pydantic 2.14, uvicorn 0.54, SQLAlchemy 2.1, openpyxl 3.1.5, fpdf2 2.9 · **미설치: fastapi, pytest** → requirements에 버전 고정 필요.

### 선택
| 계층 | 선택 | 이유 |
|---|---|---|
| DB | SQLite (WAL, `PRAGMA foreign_keys=ON`) | 로컬 transactional 데모. 파일 1개로 재현 |
| 마이그레이션 | 번호 붙은 순수 SQL 파일 + 최소 러너 (`schema_migrations` 테이블) | 제약·트리거가 SQL로 드러나고, 독립 SQL 검증과 같은 언어 |
| 데이터 접근 | 표준 `sqlite3` + 명시적 SQL (ORM 미사용) | 분석 SQL·검증 SQL 투명성. SQLAlchemy는 불필요 |
| API | FastAPI + pydantic | 권한 의존성 주입, OpenAPI 자동 문서 |
| UI | 서버가 서빙하는 정적 HTML/CSS/JS + ECharts | my-analytics-site 구조(EA.boot, 페이지별 모듈) 참고 |
| Excel | openpyxl | 이미 설치 |
| PDF | fpdf2 + 한글 TTF 임베딩 (OFL 글꼴 동봉) | 이미 설치, 순수 Python. 한글 렌더링을 1순위 검증 |
| 테스트 | pytest | 인수 테스트를 그대로 코드화 |

### DB 계층 구조
```
seed_*        CSV 원본 그대로 적재(TEXT), 해시 기록 — 불변, 재적재 idempotent
core tables   타입·PK/FK·CHECK·유일 인덱스·이력 테이블 (운영 SSOT)
views         v_employee_asof(d), v_org_tree_asof(d), v_reporting_line_asof(d) 등 날짜 파라미터 조회
ops tables    certificate_*, import_*, audit_logs(append-only 트리거), hr_actions, users, role_assignments
analytics     snapshot_runs(버전/정의버전/검증결과) + snapshot_payload — 개인 상세 미포함
```

### SQLite에서 강제할 무결성 (DB 레벨)
- PK/FK/UNIQUE: employee_id, certificate_no, (review year, employee), (publication, author_order) 등
- 구간 중첩 금지(PRIMARY assignment, 보상, 조직 버전): SQLite는 exclusion 제약이 없으므로 **INSERT/UPDATE 트리거**로 거절
- 조직 트리 순환: 트리거에서 재귀 CTE로 검사
- audit_logs: UPDATE/DELETE 거부 트리거
- 낙관적 잠금: 쓰기 대상 테이블에 `row_version` 컬럼, 업로드·화면 수정 시 비교

### 파일 구조 (제안)
```
app/
  main.py              FastAPI 앱, 정적 파일 마운트
  db.py                연결, PRAGMA, 트랜잭션 헬퍼
  auth.py              세션, 역할/범위 검사 (행·열·액션)
  routers/             employees.py, org.py, quality.py, ... (단계별 추가)
  services/            asof.py(날짜 기준 조회), headcount.py, ...
migrations/
  0001_core.sql  0002_history_ext.sql  0003_ops.sql  ...
seed/
  load_seed.py         CSV → seed_* → core 변환 (idempotent)
verify/
  independent_sql.py   서비스 코드와 분리된 검증 SQL
  fixtures.py          Q01–Q08 변형을 복제 DB에 적용
web/                   index.html, employees.html, employee.html, org.html, quality.html, assets/
tests/                 test_phase0_baseline.py, test_phase1_employee360.py, ...
var/                   hris.db (gitignore), 업로드 임시, 생성 PDF — 정적 공개 경로 밖
requirements.txt
```
기존 루트 파일(`build_snapshot.py` 등)은 **CSV 기반 레퍼런스 엔진으로 그대로 유지**하고, DB 엔진 결과와 상호 대조한다.

---

## 6. 기능 간 연계 (데이터 흐름 기준)

```
requisition(Accepted) ─입사 처리─▶ employment_spell + employee + assignment + comp + position_history
                                   └▶ requisition.filled_employee_id, planned_event 완료 (이중 집계 방지)
transfer(발령)  ─▶ 이전 구간 valid_to = 효력일, 새 구간 생성 (assignment/position) ─▶ 조직도·HC·보고선 자동 반영
termination    ─▶ spell 종료, assignment/comp/리더십 구간 종료, grant 상태 ─▶ 재직증명서 불가, 경력증명서 가능
review(FINAL)  ─▶ 잠금 ─▶ bonus_payment(실지급)은 별도 승인 레코드, comp 목표 PBB와 분리
모든 쓰기       ─▶ audit_logs(before/after, correlation_id) ─▶ 품질 검사 ─▶ snapshot 재생성 ─▶ 독립 SQL 통과 시 게시
certificate    ─▶ 발급 시점 payload_json 고정 + SHA-256 ─▶ 이후 발령과 무관
```
핵심 원칙: **현재값 컬럼(employees.current_org_id, position, job_title 등)은 쓰기 대상이 아니라 이력에서 파생되는 캐시**. 화면·API는 이력 + 기준일로만 계산한다.

---

## 7. 구현 순서 (단계 0–1 상세)

**Phase 0 — DB 초기화·계약 (첫 작업)**
1. requirements.txt 고정, `py -m venv` 안내
2. migrations 0001–0003 작성, 러너
3. seed 적재(idempotent: 두 번 실행해도 행수·해시 동일)
4. 테스트: 위 §1 golden 값 전부, PK/FK/구간 위반 INSERT 거절, Q01–Q08 복제 DB 변형 시 FAIL 탐지, 기존 CSV 엔진과 DB 엔진 값 대조
5. §3 이슈를 품질 규칙(PASS/WARN/FAIL)으로 등록 — B1·B2는 WARN

**Phase 1 — Employee Directory + Employee 360 + 날짜별 조직도 + 데이터 검증 화면**
- 디렉터리: 기준일·재직상태·국가·조직·직군 필터, 서버 페이징
- 360: §2 탭을 실제 테이블에 연결, 각 값 옆 원본 ID, 미확인 표시, 권한 없는 탭은 서버에서 403
- 조직도: 기준일 선택, distinct HC, 겸직 별도 표시, 리더 미확인 표시
- 품질 화면: 규칙·결과·기준일·스냅샷 버전

이후 Phase 2–6은 `03_WORKFLOWS_TESTS.md` 순서 그대로.

---

## 8. UI 참고 메모
사용자가 UI 톤 참고로 반도체/AI 인프라 기업 웹사이트를 제시함. 단, 01_DESIGN 원칙("실제 회사 브랜드를 공개 저장소에 사용하지 않는다")에 따라 **로고·회사명·브랜드 색상은 사용하지 않고**, 레이아웃 밀도·타이포 톤 정도만 참고한다. 화면은 NEXORA(가상) 명의로 유지.

---

## 9. 진행 상태
Phase 0 완료 → `05_PHASE0_STATUS.md`. 인증·화면·Excel·PDF는 미구현.
