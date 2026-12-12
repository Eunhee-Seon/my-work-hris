"""Synthetic gender for the synthetic_v2 demo profile (NEXORA_DATA_V2 has no gender field).

Deterministic. Target mix ~80% male / 20% female (typical of semiconductor R&D; demo realism request 2026-12-12).
Female = female-typical given names, in a stable hash order, up to the 20% target; everyone else is male. Some
female-typical names are therefore marked M (basis RATIO_ADJUSTED). Fictional demo attribute only — not inferred
from or about any real person.

Writes: data_synthetic_v2/gender_profile.csv (employee_id, gender F|M, basis NAME_TYPICAL|AMBIGUOUS_ASSIGNED|RATIO_ADJUSTED)
Run:    python scripts/gen_synthetic_v2_gender.py
"""
import csv
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "NEXORA_DATA_V2" / "enrichment" / "employee_profiles.csv"
OUT = ROOT / "data_synthetic_v2" / "gender_profile.csv"

FEMALE = {"나윤", "다은", "다현", "민서", "민지", "서연", "소연", "예린", "유나", "은서", "채원", "하린",
          "Amelia", "Ananya", "Chloe", "Emily", "Lena", "Maya", "Mia", "Neha", "Olivia", "Rachel", "Sarah", "Sophia"}
MALE = {"도윤", "도현", "민재", "성민", "시우", "예준", "우진", "재현", "정우", "준서", "준혁", "지훈", "하준", "현우",
        "Arjun", "Daniel", "David", "Dev", "Eric", "Ethan", "Felix", "Lucas", "Lukas", "Michael", "Nathan", "Noah", "Vikram"}


FEMALE_SHARE = 0.20


def given(display_name: str, english_name: str) -> str:
    if display_name and all("가" <= ch <= "힣" for ch in display_name):
        return display_name[1:]                          # Korean: surname is the first syllable
    return (english_name or display_name).split()[0]


def main():
    with open(SRC, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    h = lambda eid: hashlib.sha256(("nexora-gender:" + eid).encode()).hexdigest()
    fem = sorted((r["employee_id"] for r in rows if given(r["display_name"], r["english_name"]) in FEMALE), key=h)
    keep_f = set(fem[:round(len(rows) * FEMALE_SHARE)])
    out = []
    for r in rows:
        g, eid = given(r["display_name"], r["english_name"]), r["employee_id"]
        if eid in keep_f:
            sex, basis = "F", "NAME_TYPICAL"
        elif g in FEMALE:
            sex, basis = "M", "RATIO_ADJUSTED"
        elif g in MALE:
            sex, basis = "M", "NAME_TYPICAL"
        else:                                            # names used for both genders (지민, 수빈, Alex, Taylor, ...)
            sex, basis = "M", "AMBIGUOUS_ASSIGNED"
        out.append({"employee_id": eid, "gender": sex, "basis": basis})
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["employee_id", "gender", "basis"])
        w.writeheader()
        w.writerows(out)
    f_n = sum(o["gender"] == "F" for o in out)
    print(f"{OUT.relative_to(ROOT)}: {len(out)} rows, F {f_n} / M {len(out) - f_n}, ambiguous {sum(o['basis'] != 'NAME_TYPICAL' for o in out)}")


if __name__ == "__main__":
    main()
