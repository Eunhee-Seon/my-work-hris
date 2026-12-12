# 06 · Phase 1–6 결과 및 교차검증 목록
2026-12-12 · 원본 `data/`, `data_extension/` CSV 변경 없음 (테스트로 해시 확인)

## 실행
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m app.cli all --reset      # 마이그레이션→시드→데모계정→품질→레퍼런스대조→분석 게시→공개 JSON
.\.venv\Scripts\python.exe -m pytest -q                 # 56 passed (Phase0 31 + E2E 25)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload   # http://127.0.0.1:8000/login.html
```
공개 정적 데모: `public/index.html` (집계만, 보상·성과·사번 없음).

### 데모 계정 (비밀번호 기본값 `nexora-demo`, `$env:HRIS_DEMO_PASSWORD`로 변경)
| 로그인 | 역할 | 범위 |
|---|---|---|
| hradmin | HR_ADMIN (+본인) | 전체, 제한정보 열람(감사 기록), 보상 제외 |
| hrops | HR_OPS | 요청 작성, 승인 불가 |
| comphr | COMP_HR | 보상·Excel 보상 업로드 |
| recruiter | RECRUITER | 채용 |
| manager | MANAGER | ORG:HW 하위 + 본인 |
| exec | EXEC_FINANCE | 집계만 |
| employee | EMPLOYEE | 본인만 |

## 구현 범위
| Phase | 내용 |
|---|---|
| 1 | 로컬 인증(scrypt, HttpOnly 세션 쿠키, CSRF 헤더), 역할·행 범위 권한, 직원 목록/360, 기준일 조직도, 품질 화면 |
| 2 | Core HR 요청→다른 사용자 승인(4-eyes)→단일 트랜잭션+감사(전/후). 입사(Accepted TO만, TO→Filled 연결), 퇴사, 전보, 휴직 시작/복귀(시행일 정책 버전), 보상 변경(버전 고정) |
| 3 | 재직/경력증명서: 자격검사(휴직자 허용, 발급일 기준만), 승인, 내용 동결(JSON+sha256), 재발급·취소, PDF(DEMO 워터마크) |
| 4 | Excel 권한별 다중시트 내보내기(수식 주입 방지), 보상 업로드: 스테이징→검증→차이→전부 또는 전무 커밋, 중복 파일 차단, 빈칸=변경없음, 수식 셀 거절 |
| 5 | 성과평가 상태전이·FINAL 잠금·정정이력, 성과급(1/1 재직 기준 규칙), 채용 파이프라인, 연구(특허·논문·과제) 요약 |
| 6 | 분석 스냅샷: 증감 기여분해, ±5% 변화, n<5 억제, 전망(계획 이벤트 중복 제거), 고정 OT 반영 보상, 품질 FAIL 0 & 독립 SQL 192항목 0 불일치일 때만 게시 |

최종 빌드: 품질 40규칙 FAIL 0 / WARN 3 / INFO 3, 레퍼런스 622항목 0 불일치, 게시 PUBLISHED(192/0).

## 미구현 / 제한
- **SSO(OIDC) 전환은 향후 과제** (2026-12-12 논의): 운영 시 IdP는 신원만, 권한은 HRIS 역할 테이블 유지, 사전 등록 계정만 연결, 퇴사 시 세션 즉시 만료, 로컬 로그인은 데모·비상용 플래그로 유지. 현재는 로컬 로그인(D6) 그대로
- 근태 입력(D2: 시드 조회만), 리더 변경 UI(리더 본인 전보는 거절됨 → 리더 교체 먼저 필요), 로그인 횟수 제한, 비밀번호 변경 화면
- 휴직 정책 파라미터(최대일수·분할횟수)는 NULL — HR이 입력해야 제한 적용(법정값 임의 입력 안 함)
- 증명서 양식은 데모용이며 법적 서식 적합성 주장 안 함. PDF 폰트는 로컬 Malgun Gothic(공개 배포 시 `HRIS_PDF_FONT`로 OFL 폰트 지정)
- ECharts는 CDN 로드

## 교차검증 필요 항목
1. **증명서 PDF 시각 확인** — 자동 렌더 확인은 못 함. 로그인(hradmin) → 증명서 → 발급 후 PDF 열어 한글·표·워터마크 확인
2. **"미래 기준" 해석** — 발급일=기준일로만 구현(과거·미래 지정 불가). 미래 날짜 지정이 필요하면 알려줘
3. **고정 OT 12h/주** — KR·US 전원에 적용(월 한도 = 12 × 평일수/5). US 제외 여부
4. **PBB 1/1 재직 기준** — 시드 232건 위반 0. 입사 연도 일할/최소 재직기간 규칙 있는지
5. **권한 매트릭스** — HR_ADMIN이 보상 못 봄, MANAGER는 HW 하위, EXEC 집계만. 실제 운영과 맞는지
6. **분석 가정** — 변화 임계 ±5%, 소집단 억제 n<5
7. **근태 시드 불일치 40건(WARN)** — 휴직 기간이 근태에 미반영. 시드 한계로 표시만
8. **HR=팀 단위** — NX0095 직책은 리더 이력(Team Lead) 기준으로 확정, INFO로 표시
