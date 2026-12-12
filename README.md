# NEXORA HRIS | Portfolio v1.0

100% synthetic data. 설계 및 개발용 시드 패키지이며 완성된 웹 애플리케이션이 아닙니다.

## Windows / VS Code
1. ZIP 내부 `my-work-hris` 폴더를 `C:\edata9-work`에 압축 해제합니다. 기존 폴더가 있다면 덮어쓰지 말고 백업 후 병합하세요.
2. VS Code에서 File > Open Folder > `C:\edata9-work\my-work-hris`.
3. 터미널에서 `py build_snapshot.py`, `py verify_extension.py` 실행. Python 3.10+ 표준 라이브러리만 필요합니다. `py`가 없으면 `python` 사용.
4. `IMPLEMENTATION_PROMPT.md`를 코딩 에이전트에 전달합니다. 먼저 계획과 데이터 계약을 확인하고 DB/테스트부터 구현합니다.

## 회사 도입

실제 회사 환경 구현·운영 명세: [COMPANY_IMPLEMENTATION_SPEC.md](COMPANY_IMPLEMENTATION_SPEC.md)

## 파일 안내
- 01_DESIGN.md: 최종 설계, 메뉴, 보안, Excel, 증명서, 분석
- 02_DATA_MODEL.md: Mermaid ERD, 키 및 테이블 계약
- 03_WORKFLOWS_TESTS.md: 업무 프로세스, 완료 기준, 구현 순서
- IMPLEMENTATION_PROMPT.md: VS Code 에이전트용 마스터 프롬프트
- BASELINE_DATA.xlsx: 원래 20개 시트의 읽기용 기본 데이터(확장 데이터는 별도 CSV)
- data/: 기존 19개 CSV 원본, 변경 없음
- data_extension/: 추가 22개 CSV, 그 중 8개는 운영 시 생성하는 빈 템플릿
- generate_extension.py: 추가 데이터 재생성
- build_snapshot.py / output/: 기존 분석 엔진 및 독립 SQL 검증 결과
- verify_extension.py: 확장 시드 키·참조·날짜 기본 검증
- BASELINE_README.md: 기존 분석 엔진의 범위와 한계

## 범위 및 제한
원본 CSV는 시드이며 실제 운영 DB의 역할을 하지 않습니다. 추가 시드의 조직 이력은 신설일 기준 초기 버전이며 실제 개편/명칭 변경은 미모델링. 직책/보고선/국가 변경 이력은 불완전하므로 과거 직책·법인·보고선은 미확인 상태로 표시하거나 시드 확장 필요. 재입사도 미모델링. 평가/연구/근태/성과급 데이터는 가상의 운영 예시이며 분석 엔진에 아직 연동되지 않았습니다. 실제 발급·PDF·업로드·인증·웹 화면·DB 마이그레이션 미구현. 스톡 거래와 발급/감사/승인 기록은 빈 시드로 실제 작업 중 생성합니다. 독립 SQL 검증은 기본 HC/보상/TO 지표 일부에 한함. 회사·개인 식별 정보와 보상 수준은 공개용 합성 데이터만 사용하세요. 기존 수업 저장소는 참고용, 수정하지 않습니다.

## Read-only showcase on Vercel
For showing the screens to others. Nothing can be changed there; all writes stay local.
1. `python scripts/export_demo_db.py` — copies `var/hris_synthetic_v2.db` (or a given DB) to `deploy/hris_demo.db` (sessions removed). Commit it.
2. Vercel: import the repo (FastAPI preset, entry `index.py`), set env `HRIS_READONLY=1` and either
   - `HRIS_OPEN_VIEW=1` — no login wall: visitors see the app as `HRIS_VIEW_AS` (default hradmin); "계정 전환" switches the demo account without a password, or
   - `HRIS_DEMO_PASSWORD=<shared password>` — viewers log in with the demo account names and that password (optional `HRIS_SESSION_SECRET`).
3. In both cases Save actions return "조회 전용 데모" (403). Responses carry `X-Robots-Tag: noindex`.
