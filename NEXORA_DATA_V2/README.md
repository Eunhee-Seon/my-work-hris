# NEXORA HRIS — Synthetic Dataset V2
기준일 2026-12-12 / 100% 가상 데이터 / 실존 인사정보 아님

## 사용법
- `baseline/`: 최초 제공한 my-work-hris-v1.1.zip의 42개 CSV 원본 사본. 기존 테스트 기준이며 그대로 보존한다.
- `enrichment/`: 기존 사번·TO·평가·보상 ID를 활용한 추가/보완 자료. 운영 DB에 직접 덮어쓰는 파일이 아니다.
- `review_views/`: Excel과 화면 검수용으로 파생한 통합 조회표. 원천 테이블로 중복 적재하지 않는다.
- `manifest.json`: 파일별 레코드 수 및 SHA-256.

현재 VS Code에서 작업 중인 최신 0008 이후 스키마/권한 및 Recruiting 최종 구현을 확인한 후, 별도 demo DB에서 매핑·적재한다. 기존 data/, data_extension/, var/hris.db 및 원래 golden 테스트는 변경하지 않는다. 최신 로컬 스키마를 직접 확인하지 않았으므로 이 CSV는 바로 실행 가능한 migration/seed loader가 아니다.

## 반영 지침
| 파일 | 연결 키와 적용 방식 |
|---|---|
| employee_profiles | employee_id로 성명/영문명 및 인적정보 보완. 연락처 TEST 토큰, 이메일 .invalid. 실전 발송 금지. |
| education_details | employee_id + degree + school_code + start_date + end_date로 기존 학력 보완. 기존 학교 코드 유지. |
| career_details | employee_id + company_code + start_date + end_date로 기존 경력 보완. |
| leave_additions | 기존 12건에 13건 추가, 현재 4/예정 3/복직 6. 상태 및 예정/실제 복직일을 최신 스키마에 매핑. |
| attendance_reconciled | 기존 근태 3,083건에 대한 교체 제안. 직원의 고용기간과 휴직 구간을 평일 기준으로 재계산. 실제 공휴일·연차·법정 근태 기준 아님. |
| review_details / reviewers | review_id로 보완. 과거 평가자 확인 불가 시 공란 유지. |
| role_specific_goals | 기존 788개 목표를 대체하는 1,182개 제안(평가당 3개). 추가 합산 금지. |
| performance_evidence | review_id, employee_id로 연결. 기존 특허/논문은 원천 ID 참조; 독립 연구관리 시스템 아님. |
| comp_change_details | comp_id / previous_comp_id로 변경 사유, 이전 평가 연결. 원본 439개 보상 금액/효력일 유지. |
| awards / discipline_records | employee_id로 연결. 확정·취소·이의제기·정정 구분. |
| training_additions | 기존 225개 교육에 410개 추가. |
| org_version_proposals | 5개 조직의 명칭 변경만 제안. 조직코드/소속/인원 유지. 기존 버전을 효력일에 종료 후 새 버전 추가. 전면 통폐합 및 신규 조직 이동 시나리오는 별도 운영 테스트 필요. |
| exit_interviews | 직원 및 퇴사 효력일로 연결. 38건 실시, 4건 거부, 3건 미실시. |
| requisition_details / recruiting_participants / recruiting_bottlenecks | requisition_id 및 employee_id 참조. 과거 면접 참여자는 가상 배정 사례이며 실제 참석 사실이 아님. 기존 면접 이벤트가 한 단계뿐이므로 1·2차 세부 퍼널 값은 미확인. |
| recruitment_channels / vendor_contracts / contract_refund_bands | 채널·계약 ID·계약 효력기간. 계약 문서 참조는 가상 문서 ID이며 실제 파일/URL이 아님. |
| offers | 기존 후보자 235개 오퍼의 가상 처우/결과 보완. |
| candidate_additions / candidate_event_additions / offer_additions | 기존 TO에 18명 추가 최종 후보자(15 거절, 3 수락 후 입사 포기), 모두 미입사. 기존 원천 후보자와 별도 ID. 상태 enum 매핑 필요. |
| channel_override_proposals | NX0008, NX0046의 채용 경로를 V2 데모에서만 Agency로 변경하는 명시적 제안. 해당 2명의 실제 단기 퇴사 날짜를 활용해 환급 검수. V1 원본은 변경하지 않는다. |
| recruitment_costs / recruitment_refunds | 사번, TO, 후보자, 계약 ID 연결. 직접비와 공통비 구분. 실제 환급액만 순비용에 차감. 계약 기준은 달력월, 상한일 미포함. 계약 예외 및 통지 조건 검토 후 확정. |
| refund_test_fixtures | 전액/부분 환급, 대체 채용, 제외, 검토, 기간 만료 6개의 독립 시험 사례. 운영 집계에서 제외. |
| validation_results | 이 데이터 생성 단계에서 수행한 검증 결과. 최신 앱 테스트 실행 결과 아님. |

## VS Code에 전달할 지시문
기존 개발을 완료한 후, 이 폴더를 별도 seed profile `synthetic_v2`로 연결해줘. 최신 마이그레이션과 API를 먼저 검토하여 컬럼/enum/ID 매핑표를 작성하고, 필요한 신규 필드만 추가해. 기존 baseline과 golden tests, 운영 DB는 수정하지 마. `review_views`와 `refund_test_fixtures`는 운영 데이터에 중복 적재하지 말고, 원천 자료의 ID로 연결해. 채널 변경 제안 2건과 조직 명칭 변경 5건은 V2에서만 적용 여부를 명시해. 검증 후 별도의 demo DB에 반영하고 기존 기준과 V2 기대값을 구분해 비교해줘. 휴직은 재직 HC 포함, 예상 환급과 확정 환급 분리, 오퍼 수락 후 입사 포기 구분. 계약서 링크와 연락처는 모두 가상이며 외부 발송하지 마.

## 가정 및 한계
기존 재직 180명(KR 144, US 36), 퇴사 45명, 2027-Q1 승인 TO 41석, 기존 보상 금액 및 입퇴사일 보존. 현재 휴직 4명은 180명에 포함. 생년월일과 이름은 생성한 가상 값이며 실제 인물과 무관. 학력/경력 날짜, 스톡옵션, PBB 등 기존 원본의 한계는 보존하며 자동 수정하지 않음. 본 파일의 검증은 생성된 자료의 일부 참조/산식/날짜/원본 보존 검증이며, 원래 622개 교차검증 및 앱 테스트가 재실행된 것은 아님. 기존 평가 및 연봉 인상률 관계를 인과관계로 해석하지 않는다. 계약 조건과 비용은 설명용이며 실제 계약이나 회계 자료가 아님. 실제 인사정보는 공개 포트폴리오에 넣지 않는다.
