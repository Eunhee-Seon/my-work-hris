# 05 · Phase 0 결과 (DB 초기화 · 계약 · 검증)
2026-12-12 · 원본 CSV 변경 없음(테스트로 해시 확인)

## 실행 방법 (Windows / VS Code 터미널)
```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.cli all --reset     # 마이그레이션 → 시드 → 품질 규칙 → 레퍼런스 대조
.\.venv\Scripts\python.exe -m pytest -q                # 31 tests
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload   # http://127.0.0.1:8000/api/health
```
DB 파일: `var/hris.db` (`$env:HRIS_DB`로 변경 가능, 공개 경로 아님). 기존 `py build_snapshot.py`, `py verify_extension.py`는 그대로 동작.

## 실제 실행 결과
| 항목 | 결과 |
|---|---|
| 마이그레이션 | 0001_core / 0002_extension / 0003_ops / 0004_integrity (트리거 47개) |
| 시드 | CSV 42개(data 19 + data_extension 23) 해시 매니페스트, 32개 테이블 행수 = CSV 행수 |
| 재실행 | 두 번째 `init`은 `already-seeded` no-op, 독립 빌드 2회 논리 해시 동일 |
| DB 엔진 ↔ CSV 레퍼런스 엔진 | **622 항목 0 불일치** (월별 60개월 × HC/기초/입사/퇴사/퇴사율/그룹/국가/Base/PBB/휴직 + 채용 + 전망) → `output/verify_db.json` |
| 인수 수치 | 22/50/80/120, 180, US 36, 퇴사 45, 옵션 120, TO 41, 183 / 194.1 / 217 |
| 품질 규칙 38개 | FAIL 0 · WARN 3 · INFO 2 |
| 변형 fixture Q01–Q08 | 8/8 탐지. Q01(PK), Q02–Q06·Q08 = 제약 거절 **및** 제약 우회 시 규칙 FAIL, Q07 = 규칙(교차 테이블) |
| pytest | 31 passed |

### WARN / INFO (알려진 시드 한계, 공개 전 해소 대상 아님)
| 규칙 | 건수 | 의미 |
|---|---|---|
| ATTENDANCE_LEAVE_MISMATCH | 40 | 근태 leave_days가 휴직 이력 미반영 (D2: 근태 조회 전용) |
| SEED_POSITION_CONFLICT | 1 | NX0095 Group Lead(마스터) vs Team Lead(리더 이력) |
| VISA_EXPIRING_90D | 1 | NX0192 2027-02-05 만료 예정 (업무 알림) |
| ORG_LEADER_GAP | 27 | 신설 후 첫 리더 전 공백 → 조직도 "리더 미확인" |
| LEAVE_POLICY_PARAMS_MISSING | 3 | 휴직 정책 파라미터 HR 입력 필요 |

## DB에서 강제하는 것
- PK/FK/UNIQUE/CHECK(ISO 날짜, 구간 순서, 상태값, `visa_type`의 'N/A' 금지, Accepted/Filled TO 후보 필수, 베스팅 범위)
- 구간 중첩 금지 트리거: 재직기간, PRIMARY 발령, 겸직(동일 조직), 조직 버전, 조직 리더, 보상, 근무지, 휴직, 환율, 휴직 정책
- 이력 삭제 금지(21개 테이블), 감사 로그 append-only, FINAL 평가 잠금(정정 행 + revision_no+1만 허용), 성과급은 동일 직원 FINAL 평가 필수, 발급 증명서 내용 동결, 같은 파일 중복 커밋 금지
- 조직 트리 순환은 SQLite 트리거에서 CTE를 쓸 수 없어 규칙 ORG_TREE_VALID(모든 변경 시점 검사)로 탐지 — Phase 2 쓰기 API에서 사전 검사 추가 예정

## 모델 변경 요약 (CSV 대비)
- `employees` = 식별 정보만. 입·퇴사 → `employment_spells`(재입사 대비), 국가/오피스 → `work_location_history`(SEED_STATIC_ASSUMPTION)
- 현재 소속/직무/직책/상태는 저장하지 않고 이력+기준일로 계산. 시드 스냅샷은 `seed_employee_snapshot`에 보관해 대조만 함
- 조직 명칭·부모 SSOT = `organization_versions`
- 보상은 원통화 저장, KRW는 `fx_rates`로 환산
- 휴직: `leave_types` + 시행일 버전 `leave_policies` + `leave_records`(계획/실제 복귀, 연장·분할 연결)
- 확장 시드의 `status=SYNTHETIC` → `data_source`로 이동, 업무 상태는 별도 컬럼
- 운영 테이블: users/role_assignments/sessions, certificate_requests(검토자·반려사유·겸직/휴직 표기 옵션), import_batches/rows(NEW/UPDATE/SAME/ERROR), quality_runs/results, snapshot_runs

## 이후 진행
Phase 1–6 결과는 `06_PHASE1_6_STATUS.md` 참고.
