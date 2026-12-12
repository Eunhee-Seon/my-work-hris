"""Generate the education / career realism overlay for the `synthetic_v2` demo profile.

Why: NEXORA_DATA_V2 education_details / career_details only carry placeholder institutions
("Nexora Institute of Technology", "Vertex Systems"). The final UI/UX spec §4 asks for realistic
schools, departments, majors, labs, advisors and prior employers.

Rules kept here:
- Keys and dates come from the immutable baseline (data/education.csv, data/career_history.csv). No date,
  degree level, highest degree or experience month is changed, so headcount / tenure / experience invariants hold.
- Real university and company names are used only as plausible labels. Every career and academic
  history is FICTIONAL; advisors and labs are invented and marked "(가상)" / "(fictional)". No real person's data.
- Deterministic: the same input always yields byte-identical output (hash-seeded, no global RNG state).

Run: .venv/Scripts/python.exe scripts/gen_synthetic_v2_realism.py
Writes: data_synthetic_v2/education_profile.csv, data_synthetic_v2/career_profile.csv
"""
from __future__ import annotations

import csv
import hashlib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data_synthetic_v2"


def _read(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def h(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def pick(seq, *key):
    return seq[h(*key) % len(seq)]


def chance(p, *key) -> bool:
    return (h(*key) % 10000) / 10000 < p


# ------------------------------------------------------------------ tracks
HW = {"ASIC Engineer", "RTL Engineer", "Verification Engineer", "Hardware Systems Engineer"}
SW = {"Firmware Engineer", "Network Software Engineer", "Runtime Engineer", "QA Engineer", "SRE",
      "Data Center Engineer", "Deployment Engineer", "CTO"}
AI = {"Inference Engineer", "ML Systems Engineer", "ML Ops Engineer"}
BIZ_SALES = {"Sales Engineer", "Account Executive", "Partner Manager", "Business Development Manager", "CEO"}
BIZ_FIN = {"FP&A Analyst", "Accountant", "CFO", "Procurement Specialist", "Strategy Manager", "Strategy Consultant"}
BIZ_PEOPLE = {"Talent Acquisition", "HR Generalist"}
BIZ_MKT = {"Product Marketing Manager", "Demand Generation Specialist"}


def track(title):
    for name, s in (("HW", HW), ("SW", SW), ("AI", AI), ("SALES", BIZ_SALES), ("FIN", BIZ_FIN),
                    ("PEOPLE", BIZ_PEOPLE), ("MKT", BIZ_MKT)):
        if title in s:
            return name
    return "SW"


RESEARCH = ("HW", "SW", "AI")
TECH_TITLES = (HW | SW | AI) - {"CTO"}

# ------------------------------------------------------------------ schools (real names as labels only)
KR_TOP = ["서울대학교", "KAIST", "POSTECH", "연세대학교", "고려대학교", "성균관대학교", "한양대학교", "UNIST", "GIST", "DGIST"]
KR_MID = ["서강대학교", "경북대학교", "부산대학교", "인하대학교", "중앙대학교", "경희대학교", "아주대학교", "광운대학교",
          "숭실대학교", "전남대학교", "충남대학교", "건국대학교", "홍익대학교", "한국항공대학교", "국민대학교"]
KR_BIZ = ["서울대학교", "연세대학교", "고려대학교", "성균관대학교", "한양대학교", "서강대학교", "중앙대학교", "경희대학교",
          "이화여자대학교", "한국외국어대학교", "부산대학교"]
US_TOP = ["Stanford University", "University of California, Berkeley", "Massachusetts Institute of Technology",
          "Carnegie Mellon University", "Georgia Institute of Technology", "University of Illinois Urbana-Champaign",
          "University of Texas at Austin", "University of Michigan", "Purdue University", "Cornell University"]
US_MID = ["University of California, San Diego", "University of California, Los Angeles", "University of Southern California",
          "University of Washington", "Arizona State University", "San Jose State University", "Texas A&M University",
          "North Carolina State University", "University of Minnesota", "University of Wisconsin-Madison"]
US_BIZ = ["University of California, Los Angeles", "New York University", "University of California, Berkeley",
          "Arizona State University", "San Jose State University", "University of Southern California", "Boston University"]
INTL = {"IN": ["Indian Institute of Technology Bombay", "Indian Institute of Technology Delhi", "Indian Institute of Technology Madras",
               "BITS Pilani", "National Institute of Technology Trichy"],
        "DE": ["Technische Universität München", "RWTH Aachen University", "Karlsruher Institut für Technologie", "TU Dresden"],
        "CA": ["University of Toronto", "University of Waterloo", "University of British Columbia", "McGill University"]}
KR_SCHOOLS = set(KR_TOP + KR_MID + KR_BIZ)
# graduate schools weighted toward research universities
KR_GRAD = ["KAIST"] * 4 + ["서울대학교"] * 4 + ["POSTECH"] * 3 + ["연세대학교"] * 2 + ["고려대학교"] * 2 + \
          ["성균관대학교", "한양대학교", "UNIST", "GIST", "DGIST"]

DEPT_KR = {
    "Electrical Engineering": {"KAIST": "전기및전자공학부", "서울대학교": "전기·정보공학부", "POSTECH": "전자전기공학과", "_": "전자전기공학부"},
    "Computer Science": {"KAIST": "전산학부", "서울대학교": "컴퓨터공학부", "POSTECH": "컴퓨터공학과", "_": "컴퓨터공학과"},
    "Computer Engineering": {"KAIST": "전기및전자공학부", "서울대학교": "컴퓨터공학부", "_": "컴퓨터공학부"},
    "Industrial Engineering": {"KAIST": "산업및시스템공학과", "_": "산업공학과"},
    "Economics": {"_": "경제학부"}, "Management": {"_": "경영대학 경영학과"}, "Business": {"_": "경영학과"},
}
DEPT_EN = {"Electrical Engineering": "Electrical and Computer Engineering", "Computer Science": "Computer Science",
           "Computer Engineering": "Electrical and Computer Engineering", "Industrial Engineering": "Industrial and Systems Engineering",
           "Economics": "Economics", "Management": "Business School (MBA)", "Business": "School of Business"}
MAJOR_KO = {"Electrical Engineering": "전기전자공학", "Computer Science": "컴퓨터과학", "Computer Engineering": "컴퓨터공학",
            "Industrial Engineering": "산업공학", "Economics": "경제학", "Management": "경영학", "Business": "경영학"}

SPEC = {
    "HW": [("디지털 VLSI 설계", "VLSI Design"), ("컴퓨터 구조", "Computer Architecture"), ("SoC 설계·검증", "SoC Design & Verification"),
           ("고속 인터커넥트·SerDes", "High-speed Interconnect"), ("저전력 회로 설계", "Low-power Circuit Design")],
    "SW": [("운영체제·시스템 소프트웨어", "Operating Systems"), ("컴퓨터 네트워크", "Computer Networks"), ("임베디드 시스템", "Embedded Systems"),
           ("분산 시스템", "Distributed Systems"), ("스토리지 시스템", "Storage Systems"), ("소프트웨어 공학·테스트", "Software Engineering & Testing")],
    "AI": [("머신러닝 시스템", "ML Systems"), ("딥러닝 가속기", "DNN Accelerators"), ("컴파일러·런타임", "Compilers & Runtime"),
           ("고성능 컴퓨팅", "High-performance Computing")],
    "SALES": [("기술 경영", "Technology Management"), ("마케팅", "Marketing")],
    "FIN": [("재무", "Finance"), ("회계", "Accounting"), ("전략", "Strategy")],
    "PEOPLE": [("인사·조직", "Organizational Behavior & HR")],
    "MKT": [("마케팅", "Marketing")],
}
LAB_KO = {"디지털 VLSI 설계": "VLSI 시스템 연구실", "컴퓨터 구조": "컴퓨터 구조 연구실", "SoC 설계·검증": "SoC 설계 연구실",
          "고속 인터커넥트·SerDes": "고속 인터페이스 연구실", "저전력 회로 설계": "저전력 집적회로 연구실",
          "운영체제·시스템 소프트웨어": "시스템 소프트웨어 연구실", "컴퓨터 네트워크": "네트워크 시스템 연구실", "임베디드 시스템": "임베디드 시스템 연구실",
          "분산 시스템": "분산 컴퓨팅 연구실", "스토리지 시스템": "스토리지 시스템 연구실", "소프트웨어 공학·테스트": "소프트웨어 품질 연구실",
          "머신러닝 시스템": "머신러닝 시스템 연구실", "딥러닝 가속기": "AI 가속기 연구실", "컴파일러·런타임": "컴파일러 연구실",
          "고성능 컴퓨팅": "고성능 컴퓨팅 연구실"}

KR_SUR = ["김", "이", "박", "최", "정", "강", "조", "윤", "장", "임", "한", "오", "서", "신", "권", "황", "안", "송", "류", "홍"]
KR_GIVEN = ["민준", "서연", "도윤", "지훈", "하은", "성호", "재원", "은지", "태현", "수빈", "영훈", "지현", "동건", "혜진", "상우", "정민"]
EN_FIRST = ["Daniel", "Laura", "Michael", "Priya", "Thomas", "Elena", "Robert", "Wei", "Anna", "David", "Sarah", "Rahul", "Markus", "Julia"]
EN_LAST = ["Mercer", "Hollis", "Brandt", "Okafor", "Lindqvist", "Ramirez", "Whitfield", "Chen", "Novak", "Fischer", "Patel", "Sorensen"]


def is_kr_school(s):
    return s in KR_SCHOOLS


def advisor(school, *key):
    if is_kr_school(school):
        return f"{pick(KR_SUR, *key, 's')}{pick(KR_GIVEN, *key, 'g')} 교수 (가상)"
    return f"Prof. {pick(EN_FIRST, *key, 'f')} {pick(EN_LAST, *key, 'l')} (fictional)"


def school_for(emp, deg, tr, prev):
    eid, nat, wc = emp["employee_id"], emp["nationality"], emp["work_country"]
    research = tr in RESEARCH
    # where did this person study at this level?
    if nat in INTL and (deg == "Bachelor" or chance(0.5, eid, deg, "intl")):
        return pick(INTL[nat], eid, deg)
    us_person = nat == "US" or (wc == "US" and nat != "KR")
    if us_person:
        pool = (US_TOP + US_MID) if research else US_BIZ
        return pick(pool, eid, deg)
    if nat in INTL:  # graduate study abroad elsewhere
        return pick(US_TOP + US_MID, eid, deg, "abroad")
    # Korean nationals: graduate school often stays; some go to the US for PhD
    if prev and deg != "Bachelor" and chance(0.5, eid, deg, "stay"):
        return prev
    if research and deg == "PhD" and chance(0.3, eid, "usphd"):
        return pick(US_TOP, eid, "usphd2")
    if not research:
        return pick(KR_BIZ, eid, deg) if deg == "Bachelor" or not chance(0.3, eid, deg, "mba") else pick(US_BIZ, eid, deg)
    if deg == "Bachelor":
        return pick(KR_TOP, eid, deg) if chance(0.55, eid, "tier") else pick(KR_MID, eid, deg)
    return pick(KR_GRAD, eid, deg)


def education_rows(emp, rows):
    tr = track(emp["job_title"])
    out, prev = [], None
    for r in sorted(rows, key=lambda x: x["start_date"]):
        deg, major = r["degree"], r["major"]
        sch = school_for(emp, deg, tr, prev)
        kr = is_kr_school(sch)
        d = DEPT_KR.get(major, {"_": major})
        dept = (d.get(sch) or d["_"]) if kr else DEPT_EN.get(major, major)
        spec_ko, spec_en = pick(SPEC[tr if major not in ("Economics", "Management", "Business") or tr not in RESEARCH else "SALES"],
                                emp["employee_id"], deg, "spec")
        lab = adv = ""
        if deg in ("Master", "PhD"):
            if tr in RESEARCH and major not in ("Economics", "Management", "Business"):
                lab = (LAB_KO.get(spec_ko, spec_ko + " 연구실") + " (가상)") if kr else f"{spec_en} Lab (fictional)"
            adv = advisor(sch, emp["employee_id"], deg)
            # PhD usually continues with the master's advisor when the school is the same
            if deg == "PhD" and prev == sch and out and out[-1]["advisor_name"] and chance(0.7, emp["employee_id"], "sameadv"):
                adv, lab = out[-1]["advisor_name"], out[-1]["lab_name"] or lab
        out.append({
            "employee_id": emp["employee_id"], "degree": deg, "start_date": r["start_date"], "end_date": r["end_date"],
            "school_name": sch, "school_country": "KR" if kr else ("US" if sch in US_TOP + US_MID + US_BIZ else
                                                                   next((k for k, v in INTL.items() if sch in v), "")),
            "department": dept, "major": (MAJOR_KO.get(major, major) if kr else major),
            "specialization": ("" if deg == "Bachelor" else (spec_ko if kr else spec_en)),
            "lab_name": lab, "advisor_name": adv, "data_source": "SYNTHETIC_V2_REALISM",
        })
        prev = sch
    return out


# ------------------------------------------------------------------ employers (real names as labels; histories fictional)
EMPLOYERS = {
    "HW": [("Samsung Electronics DS부문", "LARGE_SEMI", "KR"), ("SK hynix", "LARGE_SEMI", "KR"), ("Intel", "LARGE_SEMI", "US"),
           ("Broadcom", "LARGE_SEMI", "US"), ("NVIDIA", "LARGE_SEMI", "US"), ("AMD", "LARGE_SEMI", "US"), ("Qualcomm", "LARGE_SEMI", "US"),
           ("Marvell", "LARGE_SEMI", "US"), ("Micron", "LARGE_SEMI", "US"), ("LX세미콘", "MID_SEMI", "KR"),
           ("삼성전자 System LSI", "LARGE_SEMI", "KR"), ("칩웨이브 (가상 팹리스)", "STARTUP", "KR"), ("Nimbus Silicon (fictional fabless)", "STARTUP", "US"),
           ("에이스IP (가상 팹리스)", "STARTUP", "KR"), ("세미로직 (가상 디자인하우스)", "SMB", "KR"), ("Corvid Semi (fictional)", "STARTUP", "US")],
    "SW": [("Samsung Electronics", "LARGE_TECH", "KR"), ("LG전자", "LARGE_TECH", "KR"), ("NAVER", "LARGE_TECH", "KR"), ("Kakao", "LARGE_TECH", "KR"),
           ("Cisco", "BIGTECH", "US"), ("Microsoft", "BIGTECH", "US"), ("Amazon Web Services", "BIGTECH", "US"), ("Google", "BIGTECH", "US"),
           ("Broadcom", "LARGE_SEMI", "US"), ("Intel", "LARGE_SEMI", "US"), ("SK hynix", "LARGE_SEMI", "KR"),
           ("SK텔레콤", "LARGE_TECH", "KR"), ("브릿지소프트 (가상)", "STARTUP", "KR"), ("Packetry Labs (fictional)", "STARTUP", "US"),
           ("클라우드넷 (가상)", "STARTUP", "KR"), ("오픈스택웍스 (가상 SI)", "SMB", "KR"), ("Lumen Systems (fictional)", "STARTUP", "US"),
           ("임베디드원 (가상)", "SMB", "KR")],
    "AI": [("NVIDIA", "LARGE_SEMI", "US"), ("Google", "BIGTECH", "US"), ("Microsoft", "BIGTECH", "US"), ("Amazon Web Services", "BIGTECH", "US"),
           ("NAVER Cloud", "LARGE_TECH", "KR"), ("Samsung Research", "LARGE_TECH", "KR"), ("Qualcomm", "LARGE_SEMI", "US"),
           ("딥노드 (가상 AI 스타트업)", "STARTUP", "KR"), ("TensorForge (fictional)", "STARTUP", "US")],
    "SALES": [("Intel", "LARGE_SEMI", "US"), ("Broadcom", "LARGE_SEMI", "US"), ("Marvell", "LARGE_SEMI", "US"), ("Cisco", "BIGTECH", "US"),
              ("Samsung Electronics", "LARGE_TECH", "KR"), ("SK hynix", "LARGE_SEMI", "KR"), ("Dell Technologies", "LARGE_TECH", "US"),
              ("세일즈브릿지 (가상)", "SMB", "KR")],
    "FIN": [("삼일PwC", "CONSULTING", "KR"), ("삼정KPMG", "CONSULTING", "KR"), ("Deloitte 안진", "CONSULTING", "KR"), ("EY한영", "CONSULTING", "KR"),
            ("Accenture", "CONSULTING", "US"), ("Samsung Electronics", "LARGE_TECH", "KR"), ("SK hynix", "LARGE_SEMI", "KR"),
            ("Deloitte", "CONSULTING", "US"), ("한빛테크 (가상 중견기업)", "SMB", "KR")],
    "PEOPLE": [("Samsung Electronics", "LARGE_TECH", "KR"), ("LG전자", "LARGE_TECH", "KR"), ("Coupang", "LARGE_TECH", "KR"),
               ("Accenture", "CONSULTING", "US"), ("피플링크 (가상 서치펌)", "SMB", "KR"), ("Microsoft", "BIGTECH", "US")],
    "MKT": [("Samsung Electronics", "LARGE_TECH", "KR"), ("NAVER", "LARGE_TECH", "KR"), ("Intel", "LARGE_SEMI", "US"),
            ("Cisco", "BIGTECH", "US"), ("마켓핏 (가상 스타트업)", "STARTUP", "KR")],
}
JOB_ORG = {
    "ASIC Engineer": ["SoC 설계팀", "ASIC Design Group"], "RTL Engineer": ["IP 개발팀", "RTL Design Team"],
    "Verification Engineer": ["설계검증팀", "Design Verification Team"], "Hardware Systems Engineer": ["시스템 하드웨어팀", "System Hardware Team"],
    "Firmware Engineer": ["펌웨어팀", "Firmware Team"], "Network Software Engineer": ["네트워크 소프트웨어팀", "Networking Software Group"],
    "Runtime Engineer": ["시스템 소프트웨어팀", "Platform Software Group"], "QA Engineer": ["SW 품질팀", "Test Automation Group"],
    "SRE": ["인프라 운영팀", "SRE Team"], "Data Center Engineer": ["데이터센터 인프라팀", "Data Center Operations"],
    "Deployment Engineer": ["기술지원팀", "Customer Engineering"], "Inference Engineer": ["AI 서빙팀", "Inference Platform Team"],
    "ML Systems Engineer": ["AI 시스템팀", "ML Infrastructure"], "ML Ops Engineer": ["MLOps팀", "ML Platform"],
    "Sales Engineer": ["기술영업팀", "Field Application Engineering"], "Account Executive": ["영업팀", "Enterprise Sales"],
    "Partner Manager": ["파트너영업팀", "Partner Sales"], "Business Development Manager": ["사업개발팀", "Business Development"],
    "FP&A Analyst": ["재무기획팀", "FP&A"], "Accountant": ["Assurance", "회계팀"], "Procurement Specialist": ["구매팀", "Global Sourcing"],
    "Strategy Manager": ["Strategy & Operations", "전략기획팀"], "Strategy Consultant": ["Strategy & Operations", "Deal Advisory"],
    "Talent Acquisition": ["채용팀", "Talent Acquisition"], "HR Generalist": ["인사팀", "HR Business Partner"],
    "Product Marketing Manager": ["제품마케팅팀", "Product Marketing"], "Demand Generation Specialist": ["마케팅팀", "Demand Generation"],
    "CEO": ["사업부", "Business Unit"], "CTO": ["연구소", "Engineering"], "CFO": ["재무실", "Finance"],
}
EXEC_PATH = {"CEO": ["Director, Business Development", "General Manager"], "CTO": ["Engineering Manager", "Engineering Director"],
             "CFO": ["Finance Manager", "Finance Director"]}
ORG = {
    "HW": ["SoC 설계팀", "ASIC Design Group", "Design Verification Team", "Physical Design Team", "IP 개발팀", "System Hardware Team"],
    "SW": ["플랫폼 소프트웨어팀", "Networking Software Group", "Firmware Team", "Infrastructure Engineering", "SRE Team", "Test Automation Group"],
    "AI": ["AI 시스템팀", "ML Infrastructure", "Inference Platform Team", "AI Compiler Team"],
    "SALES": ["Enterprise Sales", "Field Application Engineering", "Business Development", "Partner Sales"],
    "FIN": ["Assurance", "Deal Advisory", "Strategy & Operations", "재무기획팀", "구매팀"],
    "PEOPLE": ["Talent Acquisition", "인사팀", "HR Business Partner"],
    "MKT": ["Product Marketing", "Demand Generation", "마케팅팀"],
}
DUTY = {
    "ASIC Engineer": "ASIC 블록 마이크로아키텍처 설계, 합성·타이밍 클로저 협업",
    "RTL Engineer": "SystemVerilog RTL 설계 및 린트·CDC 검토",
    "Verification Engineer": "UVM 기반 검증 환경 구축, 커버리지 클로저",
    "Hardware Systems Engineer": "보드·시스템 브링업, 신호 무결성 검증",
    "Firmware Engineer": "펌웨어·부트로더 개발, 디바이스 드라이버 연동",
    "Network Software Engineer": "네트워크 스택·드라이버 개발, 성능 최적화",
    "Runtime Engineer": "런타임·드라이버 API 개발, 메모리 관리 최적화",
    "QA Engineer": "테스트 계획 수립, 자동화 회귀 테스트 운영",
    "SRE": "서비스 신뢰성 지표 운영, 장애 대응 자동화",
    "Data Center Engineer": "데이터센터 서버·네트워크 구축 및 운영",
    "Deployment Engineer": "고객 환경 배포·통합 지원",
    "Inference Engineer": "추론 서빙 최적화, 양자화·커널 튜닝",
    "ML Systems Engineer": "분산 학습 인프라, 가속기 연동",
    "ML Ops Engineer": "ML 파이프라인·모델 배포 자동화",
    "Sales Engineer": "고객 기술 검증(PoC), 솔루션 제안",
    "Account Executive": "주요 고객사 영업, 계약 협상",
    "Partner Manager": "파트너 프로그램 운영, 공동 영업",
    "Business Development Manager": "신규 사업 기회 발굴, 제휴 협상",
    "FP&A Analyst": "예산 편성, 월별 실적 분석",
    "Accountant": "결산·세무 신고 지원, 내부통제",
    "Procurement Specialist": "부품 구매, 공급사 관리",
    "Strategy Manager": "중장기 전략 수립, 시장 분석",
    "Strategy Consultant": "전략 컨설팅 프로젝트 수행",
    "Talent Acquisition": "엔지니어링 채용, 채용 채널 운영",
    "HR Generalist": "인사 운영, 제도 기획 지원",
    "Product Marketing Manager": "제품 포지셔닝, 출시 커뮤니케이션",
    "Demand Generation Specialist": "리드 생성 캠페인 운영",
    "CEO": "사업 총괄 및 경영", "CTO": "기술 조직 총괄", "CFO": "재무 조직 총괄",
}
PRIOR_TITLE = {  # what the same function is called at a previous employer
    "ASIC Engineer": "ASIC Design Engineer", "RTL Engineer": "RTL Design Engineer", "Verification Engineer": "Design Verification Engineer",
    "Hardware Systems Engineer": "Hardware Engineer", "Firmware Engineer": "Firmware Engineer", "Network Software Engineer": "Software Engineer (Networking)",
    "Runtime Engineer": "System Software Engineer", "QA Engineer": "Software QA Engineer", "SRE": "Site Reliability Engineer",
    "Data Center Engineer": "Infrastructure Engineer", "Deployment Engineer": "Field Deployment Engineer", "Inference Engineer": "ML Engineer",
    "ML Systems Engineer": "ML Infrastructure Engineer", "ML Ops Engineer": "MLOps Engineer", "Sales Engineer": "Field Application Engineer",
    "Account Executive": "Account Manager", "Partner Manager": "Channel Manager", "Business Development Manager": "Business Development Manager",
    "FP&A Analyst": "Financial Analyst", "Accountant": "Auditor", "Procurement Specialist": "Buyer", "Strategy Manager": "Consultant",
    "Strategy Consultant": "Consultant", "Talent Acquisition": "Recruiter", "HR Generalist": "HR Specialist",
    "Product Marketing Manager": "Marketing Manager", "Demand Generation Specialist": "Marketing Specialist",
    "CEO": "General Manager", "CTO": "Engineering Director", "CFO": "Finance Director",
}


def months(a, b):
    a, b = date.fromisoformat(a), date.fromisoformat(b)
    return (b.year - a.year) * 12 + b.month - a.month - (1 if b.day < a.day else 0)


def rank(years, country, ctype, title):
    if ctype == "CONSULTING":
        return ["Consultant", "Senior Consultant", "Manager", "Senior Manager", "Director"][min(4, int(years // 3))]
    if ctype in ("UNIVERSITY", "INSTITUTE"):
        return ""
    if title in ("CEO", "CTO", "CFO"):
        return ("Vice President" if country == "US" else "상무") if years >= 12 else ("Director" if country == "US" else "부장")
    if title not in TECH_TITLES:
        if country == "KR":
            return ["사원", "대리", "과장", "차장", "부장"][min(4, int(years // 3))]
        return ["Associate", "Manager", "Senior Manager", "Director"][min(3, int(years // 4))]
    if country == "KR":
        return ["사원", "선임", "책임", "수석"][min(3, int(years // 4))]
    return ["Engineer", "Senior", "Staff", "Principal"][min(3, int(years // 4))]


def career_rows(emp, rows, edu):
    tr = track(emp["job_title"])
    eid, title = emp["employee_id"], emp["job_title"]
    last_grad = max((e["end_date"] for e in edu), default=None)
    phd_end = next((e["end_date"] for e in edu if e["degree"] == "PhD"), None)
    out, used = [], set()
    for k, r in enumerate(sorted(rows, key=lambda x: x["start_date"])):
        years = months(last_grad, r["start_date"]) / 12 if last_grad and last_grad <= r["start_date"] else 0
        dur = months(r["start_date"], r["end_date"])
        postdoc = (phd_end and k == 0 and tr in RESEARCH and months(phd_end, r["start_date"]) <= 6 and dur <= 36
                   and chance(0.6, eid, "postdoc"))
        if postdoc:
            kr = emp["nationality"] == "KR" and chance(0.6, eid, "pdkr")
            comp = (pick(KR_TOP, eid, "pd"), "UNIVERSITY", "KR") if kr else (pick(US_TOP, eid, "pd"), "UNIVERSITY", "US")
            org = (LAB_KO.get(pick(SPEC[tr], eid, "pds")[0], "연구실") + " (가상)") if kr else f"{pick(SPEC[tr], eid, 'pds')[1]} Lab (fictional)"
            job = "Postdoctoral Researcher"
            duty = "박사후 연구: " + pick(SPEC[tr], eid, "pds")[0] + " 관련 과제 수행 및 논문 작성"
        else:
            if r["job_family"] == "Strategy Consultant" or r["company_code"] == "SYN-CONSULT":
                pool = [x for x in EMPLOYERS["FIN"] if x[1] == "CONSULTING"]
            else:
                pool = EMPLOYERS[tr]
            # not everyone comes from a famous company: ~30% small / fictional employers
            small = [x for x in pool if x[1] in ("STARTUP", "SMB", "MID_SEMI")]
            big = [x for x in pool if x not in small]
            src = small if (small and chance(0.3, eid, k, "small")) else big
            if emp["work_country"] == "US" and emp["nationality"] != "KR":
                prefer = "US"
            elif emp["nationality"] == "KR":
                prefer = "KR" if chance(0.7, eid, k, "krco") else "US"
            else:
                prefer = None
            cand = [x for x in src if x[2] == prefer] if prefer else src
            cand = [x for x in (cand or src) if x[0] not in used] or (cand or src)
            comp = pick(cand, eid, k, "co")
            kr_co = comp[2] == "KR" and not comp[0].isascii()
            opts = JOB_ORG.get(r["job_family"], ORG[tr])
            org = opts[0] if kr_co else opts[-1]
            if r["job_family"] in EXEC_PATH:
                job = EXEC_PATH[r["job_family"]][min(k, 1) if len(rows) > 1 else 1]
            else:
                job = PRIOR_TITLE.get(r["job_family"], r["job_family"])
            duty = DUTY.get(r["job_family"], DUTY.get(title, "직무 관련 업무"))
            if comp[1] == "CONSULTING":  # consulting firms: title = consulting grade, org = service line
                org = pick(["Assurance", "Deal Advisory", "Strategy & Operations", "Risk Advisory"], eid, k, "svc")
                job = rank(years, comp[2], comp[1], title)
                duty = "고객사 " + {"Assurance": "회계감사", "Deal Advisory": "재무실사·M&A 자문", "Strategy & Operations": "전략·운영 개선",
                                  "Risk Advisory": "내부통제·리스크 자문"}[org] + " 프로젝트 수행"
        used.add(comp[0])
        out.append({
            "employee_id": eid, "start_date": r["start_date"], "end_date": r["end_date"], "company_name": comp[0],
            "company_type": comp[1], "company_country": comp[2], "org_name": org, "job_title": job,
            "rank_title": rank(years, comp[2], comp[1], title), "responsibility": duty,
            "relevance": "현재 직무와 동일 계열" if not postdoc else "박사 연구 분야 연계",
            "data_source": "SYNTHETIC_V2_REALISM",
        })
    return out


def main():
    emp = _read(ROOT / "data" / "employees.csv")
    ed, ca = _read(ROOT / "data" / "education.csv"), _read(ROOT / "data" / "career_history.csv")
    by_ed, by_ca = {}, {}
    for r in ed:
        by_ed.setdefault(r["employee_id"], []).append(r)
    for r in ca:
        by_ca.setdefault(r["employee_id"], []).append(r)
    E, C = [], []
    for e in emp:
        er = education_rows(e, by_ed.get(e["employee_id"], []))
        E += er
        C += career_rows(e, by_ca.get(e["employee_id"], []), er)
    OUT.mkdir(exist_ok=True)
    for name, rows in (("education_profile", E), ("career_profile", C)):
        with open(OUT / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    print(f"education_profile {len(E)} rows, career_profile {len(C)} rows -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
