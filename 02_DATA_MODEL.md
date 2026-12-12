# 데이터 모델 · v1.0
기존 CSV 19개는 변경하지 않는다. 추가 시드와 빈 운영 테이블은 data_extension/에 둔다. `generate_extension.py`로 재생성 가능. 컬럼 계약은 CSV 헤더 및 아래 키 정의가 기준이다. 실제 DB DDL·제약·마이그레이션은 개발 단계에서 구현한다.

```mermaid
erDiagram
 EMPLOYEES ||--o{ ASSIGNMENTS : assigned
 ORGANIZATIONS ||--o{ ASSIGNMENTS : contains
 ORGANIZATIONS ||--o{ ORGANIZATION_HISTORY : versions
 ORGANIZATIONS ||--o{ ORG_LEADERSHIP : led_by
 EMPLOYEES ||--o{ ORG_LEADERSHIP : leads
 EMPLOYEES ||--o{ EDUCATION : studied
 EMPLOYEES ||--o{ CAREER_HISTORY : worked
 EMPLOYEES ||--o| RESTRICTED_PERSONAL : protected
 EMPLOYEES ||--o{ COMPENSATION_HISTORY : paid
 EMPLOYEES ||--o{ BONUS_PAYMENTS : receives
 EMPLOYEES ||--o{ STOCK_GRANTS : granted
 STOCK_GRANTS ||--o{ STOCK_TRANSACTIONS : changes
 EMPLOYEES ||--o{ PERFORMANCE_REVIEWS : assessed
 PERFORMANCE_REVIEWS ||--o{ PERFORMANCE_GOALS : tracks
 EMPLOYEES ||--o{ PATENT_INVENTORS : invents
 PATENTS ||--o{ PATENT_INVENTORS : includes
 EMPLOYEES ||--o{ PUBLICATION_AUTHORS : writes
 PUBLICATIONS ||--o{ PUBLICATION_AUTHORS : includes
 EMPLOYEES ||--o{ PROJECT_MEMBERS : contributes
 RESEARCH_PROJECTS ||--o{ PROJECT_MEMBERS : includes
 ORGANIZATIONS ||--o{ REQUISITIONS : requests
 REQUISITIONS ||--o{ CANDIDATES : attracts
 CANDIDATES ||--o{ CANDIDATE_STAGE_EVENTS : progresses
 EMPLOYEES ||--o{ CERTIFICATE_REQUESTS : requests
 CERTIFICATE_REQUESTS ||--o{ CERTIFICATE_ISSUES : issues
 EMPLOYEES ||--o{ LEAVE_HISTORY : takes
 EMPLOYEES ||--o{ EMPLOYEE_SKILLS : has
 EMPLOYEES ||--o{ TRAINING_HISTORY : learns
 EMPLOYEES ||--o{ MILITARY_SERVICE : serves
 EMPLOYEES ||--o{ ATTENDANCE_MONTHLY : records
```

## 기존 테이블 계약
| 테이블 | 키 / 관계 / 주의 |
|---|---|
| employees | PK employee_id, current_org_id는 표시용 캐시; 실제 소속은 assignments 기준. 재입사 미지원이므로 추후 employment_spells 분리 |
| organizations | PK org_id; parent_org_id self FK; 신설일 포함. history가 도입되면 명칭/부모/유효일의 SSOT는 history |
| assignments | PK assignment_id, FK employee_id/org_id; 재직 중 primary 한 개; concurrent 별도 |
| org_leadership | org_id/employee_id/valid_from 복합키; 리더의 유효일; 초기 공백 unknown |
| transfer_events | event_id, employee_id/from_org_id/to_org_id |
| education / career_history | 복수행; DB 내부 PK 추가, employee_id FK |
| restricted_personal | employee_id PK/FK; 민감 |
| compensation_history | comp_id PK, employee_id FK; 유효일 중복 금지, 원통화·환산 분리 |
| stock_grants | grant_id PK, employee_id FK; 원래 시드의 vested_shares_at_cutoff는 간이 수치 |
| terminations / leave_history | employee_id / leave_id PK; 종료 효력일, 휴직 종료일 |
| requisitions / candidates / candidate_stage_events | requisition_id / candidate_id / 이벤트 내부 PK; accepted_candidate_id, filled_employee_id nullable; 과거·현재 계획 구분 |
| planned_events | event_id PK; 예정 입사 employee_id는 공란 가능, req ID로 중복 방지 |
| metric_definitions / assumptions / quality_test_cases | metric_id / key / test_id PK |

## 확장 계약
| 테이블 | PK / FK / 의미 |
|---|---|
| organization_history | org_version_id PK, org_id/parent_org_id FK, 시작/종료. 같은 org_id 유효기간 겹침 금지 |
| employee_skills | employee_id + skill PK, 숙련도는 가상/검증 여부 분리 |
| patents / patent_inventors | patent_id PK / patent_id+employee_id PK; 상태별 출원/등록 날짜, 가상 식별번호 |
| publications / publication_authors | publication_id PK / publication_id+employee_id PK, 저자 순서 유일 |
| research_projects / project_members | project_id PK / project_id+employee_id+start_date PK, 참여기간 유효 |
| performance_reviews | review_id PK, employee_id FK, year+employee_id 유일; DRAFT/IN_REVIEW/FINAL; FINAL만 평가분포 |
| performance_goals | goal_id PK, review_id FK, 목표/측정 단위/결과; 달성률 정의 |
| bonus_payments | payment_id PK, employee_id/review_id FK; 실제 가상 지급액/통화/지급일, 목표 PBB 아님 |
| stock_transactions | transaction_id PK, grant_id FK; EXERCISE/CANCEL/ADJUST; 거래일/수량, 원장 잔액 음수 금지 |
| training_history / certifications | training_id / certification_id PK, employee_id FK; 만료일 선택 |
| military_service | service_id PK, employee_id FK; 기간/상태; 가상이며 법적 복무 계산 미구현 |
| attendance_monthly | employee_id+month PK; 예정일/근무일/휴가/연장 시간, 실제 급여·법규 검증용 아님 |
| certificate_requests | request_id PK, employee_id FK, type, purpose, language, requested period, status, requester, timestamps |
| certificate_issues | issue_id PK, request_id FK, certificate_no UNIQUE, issued_at, issuer, payload_json, template_version, document_hash, status, replaces_issue_id nullable, revoked_at/reason |
| hr_actions | action_id PK, source_metric, source_version, owner, due_date, status, evidence |
| audit_logs | audit_id PK, actor, action, entity, entity_id, before_json, after_json, recorded_at, correlation_id; 제한 접근 |
| import_batches / import_rows | batch_id PK / batch_id+row_no PK, file hash, validation, preview, status, actor, timestamps |
| role_assignments | user_id+role+scope PK; 사용자 인증 자체는 외부/별도 테이블 구현 |

## 결합 규칙
직원 한 명 → 여러 특허/학력/평가를 동시에 JOIN해 합계를 부풀리지 않는다. 먼저 각 업무 테이블을 사번 또는 특허 ID 수준으로 집계 후 결합. 조직 트리 순환 금지; 유효 부모가 있어야 하며 과거 리더 공백을 현 리더로 덮지 않는다. 직원 마스터와 이력의 국가/소속/직책이 충돌하면 검증 실패. 삭제 대신 종료·취소 처리, 감사 기록은 수정 금지.
