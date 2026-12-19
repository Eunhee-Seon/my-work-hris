"""Render a certificate PDF from its frozen payload (A4, KO/EN, DEMO watermark, sample seal of the fictional company, page numbers).

Korean glyphs need a TTF: $HRIS_PDF_FONT, else the bundled Nanum Gothic (app/fonts, SIL Open Font License — OFL.txt), so local
and the deployed Linux build render the same. A preview payload (no certificate number) is watermarked "미리보기 · 발급 아님".
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from fpdf import FPDF

CANDIDATES = [os.environ.get("HRIS_PDF_FONT"), str(Path(__file__).resolve().parents[1] / "fonts" / "NanumGothic-Regular.ttf"), "C:/Windows/Fonts/malgun.ttf",
              "/usr/share/fonts/truetype/noto/NotoSansKR-Regular.ttf", "/System/Library/Fonts/AppleSDGothicNeo.ttc"]

L = {
    "KO": {"EMPLOYMENT": "재직증명서", "CAREER": "경력증명서", "name": "성명", "eid": "사번", "org": "소속", "job": "직무",
           "pos": "직책", "hire": "입사일", "status": "재직 상태", "EMPLOYED": "재직 중", "EMPLOYED_ON_LEAVE": "재직 중(휴직 중)",
           "purpose": "용도", "issue": "발급일", "no": "발급번호", "period": "기간", "spell": "재직기간", "present": "현재",
           "body_emp": "위 사람은 발급일 현재 당사에 재직 중임을 증명합니다.",
           "body_car": "위 사람의 당사 경력이 위와 같음을 증명합니다.",
           "foot": "SYNTHETIC DEMO — 가상 데이터로 만든 견본이며 법적 효력이 없습니다. 직인은 가상 회사의 견본 도장입니다.", "blank": "",
           "rep": "대표이사", "seal_ring": "넥소라컴퓨팅주식회사 ★ ", "seal_mid": ["대표이사", "인"]},
    "EN": {"EMPLOYMENT": "Certificate of Employment", "CAREER": "Certificate of Career", "name": "Name", "eid": "Employee ID",
           "org": "Department", "job": "Job title", "pos": "Position", "hire": "Date of hire", "status": "Status",
           "EMPLOYED": "Currently employed", "EMPLOYED_ON_LEAVE": "Currently employed (on leave)", "purpose": "Purpose",
           "issue": "Issue date", "no": "Certificate No.", "period": "Period", "spell": "Employment", "present": "present",
           "body_emp": "This is to certify that the above person is employed by the company as of the issue date.",
           "body_car": "This is to certify that the above person's career with the company is as stated above.",
           "foot": "SYNTHETIC DEMO - sample built from fictional data; no legal effect. The seal is a sample of a fictional company.", "blank": "",
           "rep": "Chief Executive Officer", "seal_ring": "넥소라컴퓨팅주식회사 ★ ", "seal_mid": ["대표이사", "인"]},
}


def font_path() -> str:
    for c in CANDIDATES:
        if c and Path(c).exists():
            return c
    raise RuntimeError("Korean TTF font not found; set HRIS_PDF_FONT")


class CertPDF(FPDF):
    def __init__(self, footer_text: str, cert_no: str, mark: str = "DEMO / 견본"):
        super().__init__(format="A4")
        self.footer_text, self.cert_no, self.mark = footer_text, cert_no, mark

    def header(self):
        self.set_font("kr", size=60 if self.mark == "DEMO / 견본" else 44)
        self.set_text_color(235, 235, 235)
        with self.rotation(35, x=105, y=150):
            self.text(35, 170, self.mark)
        self.set_text_color(0, 0, 0)

    def footer(self):
        self.set_y(-18)
        self.set_font("kr", size=7.5)
        self.set_text_color(110, 110, 110)
        self.multi_cell(0, 4, self.footer_text, align="C")
        self.cell(0, 4, f"{self.cert_no}  ·  {self.page_no()} / {{nb}}", align="C")
        self.set_text_color(0, 0, 0)


SEAL = (196, 30, 36)


def seal(pdf: FPDF, cx: float, cy: float, t: dict, tilt: float = 0.0, r: float = 12.5):
    """Fictional company seal (round, red, rim text + 대표이사인), vector-drawn. Sample only — no legal effect."""
    import math
    with pdf.local_context(stroke_opacity=0.82, fill_opacity=0.82), pdf.rotation(tilt, x=cx, y=cy):
        pdf.set_draw_color(*SEAL)
        pdf.set_text_color(*SEAL)
        pdf.set_line_width(1.1)
        pdf.ellipse(cx - r, cy - r, 2 * r, 2 * r)
        pdf.set_line_width(0.4)
        ri = r * 0.56
        pdf.ellipse(cx - ri, cy - ri, 2 * ri, 2 * ri)
        ring = t["seal_ring"]
        pdf.set_font("kr", size=7.6)
        rb = ri + 1.4                       # baseline radius: glyphs stand between the two rings
        for i, ch in enumerate(ring):
            a = 360 * i / len(ring)
            with pdf.rotation(-a, x=cx, y=cy):
                w = pdf.get_string_width(ch)
                pdf.text(cx - w / 2, cy - rb, ch)
        top, bottom = t["seal_mid"]
        pdf.set_font("kr", size=7.2)
        pdf.text(cx - pdf.get_string_width(top) / 2, cy - 0.5, top)
        pdf.set_font("kr", size=10)
        pdf.text(cx - pdf.get_string_width(bottom) / 2, cy + 4.2, bottom)
    pdf.set_text_color(0, 0, 0)
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.2)


def render(payload_json: str) -> bytes:
    p = json.loads(payload_json)
    t = L[p["language"]]
    pv = bool(p.get("preview"))
    pdf = CertPDF(("미리보기 · 발급된 증명서가 아님 · " if pv else "") + t["foot"], p["certificate_no"], "미리보기 · 발급 아님" if pv else "DEMO / 견본")
    pdf.add_font("kr", fname=font_path())
    pdf.set_creation_date(datetime.fromisoformat(p["issue_date"]).replace(tzinfo=timezone.utc))  # deterministic output
    pdf.set_title(f"{t[p['certificate_type']]} {p['certificate_no']}")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(True, margin=25)
    pdf.add_page()
    pdf.set_font("kr", size=9)
    pdf.set_text_color(90, 90, 90)
    pdf.cell(95, 6, "NEXORA Computing · " + ("가상 회사" if p["language"] == "KO" else "fictional company"))
    pdf.cell(0, 6, f"{t['no']}: {p['certificate_no']}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(255, 201, 40)
    pdf.set_line_width(0.8)
    pdf.line(10, pdf.get_y() + 1, 200, pdf.get_y() + 1)
    pdf.set_text_color(0, 0, 0)
    pdf.ln(12)
    pdf.set_font("kr", size=24)
    title = t[p["certificate_type"]]
    pdf.cell(0, 14, " ".join(title) if p["language"] == "KO" else title, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    pdf.set_draw_color(190, 194, 200)
    pdf.set_line_width(0.2)

    def kv(k, v):
        pdf.set_font("kr", size=10.5)
        pdf.set_fill_color(246, 247, 249)
        pdf.cell(42, 10, "  " + k, border=1, fill=True)
        pdf.multi_cell(0, 10, "  " + str(v if v not in (None, "") else ""), border=1, new_x="LMARGIN", new_y="NEXT")

    kv(t["name"], p["employee"]["name"])
    kv(t["eid"], p["employee"]["employee_id"])
    if p["certificate_type"] == "EMPLOYMENT":
        e = p["employment"]
        kv(t["org"], e["org_name"])
        kv(t["job"], e["job_title"])
        kv(t["pos"], e["position"])
        kv(t["hire"], e["hire_date"])
        kv(t["status"], t[e["status"]])
        kv(t["purpose"], p["purpose"])
        body = t["body_emp"]
    else:
        c = p["career"]
        for s in c["employment_spells"]:
            kv(t["spell"], f"{s['hire_date']} ~ {s['last_working_day'] or t['present']}")
        kv(t["purpose"], p["purpose"])
        pdf.ln(4)
        widths = [46, 56, 50, 38]
        heads = [t["period"], t["org"], t["job"], t["pos"]]

        def head():
            pdf.set_font("kr", size=9.5)
            pdf.set_fill_color(232, 235, 240)
            for w, h in zip(widths, heads):
                pdf.cell(w, 8, h, border=1, fill=True, align="C")
            pdf.ln()
        head()
        pdf.set_font("kr", size=9)
        for s in c["segments"]:
            if pdf.will_page_break(8):
                pdf.add_page()
                head()
                pdf.set_font("kr", size=9)
            org = s["org_name"] + (" *" if s["assignment_type"] == "CONCURRENT" else "")
            for w, v in zip(widths, [f"{s['from']} ~ {s['to']}", org, s["job_title"], s["position"] or ""]):
                pdf.cell(w, 8, v, border=1)
            pdf.ln()
        body = t["body_car"]
    pdf.ln(14)
    pdf.set_font("kr", size=12)
    pdf.multi_cell(0, 8, body, align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    pdf.set_font("kr", size=11)
    pdf.cell(0, 8, p["issue_date"].replace("-", ". ") + "." if p["language"] == "KO" else p["issue_date"], align="C", new_x="LMARGIN", new_y="NEXT")
    if pdf.will_page_break(50):
        pdf.add_page()
    pdf.ln(14)
    y = pdf.get_y()
    pdf.set_font("kr", size=15)
    pdf.cell(0, 10, p["company"], align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("kr", size=12)
    rep = t["rep"] + ("   (인)" if p["language"] == "KO" else "")
    pdf.cell(0, 9, rep, align="C", new_x="LMARGIN", new_y="NEXT")
    w = pdf.get_string_width(rep)
    tilt = (sum(map(ord, p["certificate_no"])) % 9) - 4          # deterministic small tilt per certificate
    seal(pdf, 105 + w / 2 - (pdf.get_string_width("(인)") / 2 if p["language"] == "KO" else -12), y + 14.5, t, tilt)
    return bytes(pdf.output())
