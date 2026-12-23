"""Tailored CV + cover letter PDFs for one application.

    python make_docs.py spec.json

Everything about the candidate (name, contact details, education, experience, bullet libraries, cover letter
opening) lives in cv_profile.json (git-ignored). cv_profile.example.json shows the format with a made-up person and
is used when there is no cv_profile.json.

spec.json:
{
  "company": "Example Payments", "role": "Business Development Representative",
  "cv": {
    "summary": "Economics graduate ... Seeking a business development representative role at Example Payments.",
    "<experience key>": ["bullet", ...],   # optional per role; anything left out uses that role's default set
    "skills": ["<b>Sales:</b> ...", ...],    # optional
    "track": "sales" | "analyst"             # which default sets to use for anything left out
  },
  "cover": {"recipient": ["Example Payments Ltd", "1 Example Street", "London EC1A 1AA", "United Kingdom"],
            "paragraphs": ["...", ...]},
  "cv_only": false                           # true when the application form has no cover letter field
}

Every application gets its own tailored CV and cover letter: the summary must end by naming the role and company,
the first experience entry's bullets must be chosen for this job and the cover letter must name the role.
check_text() and check_tailored() refuse specs that break the writing rules (no comma before or after "and", no
dashes as punctuation, no buzzwords, plus any banned phrases in the profile). Output: <out dir>/<date>/ with short
file names, because some application sites reject long ones.
"""
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).parent
PROFILE_FILE = ROOT / "cv_profile.json" if (ROOT / "cv_profile.json").exists() else ROOT / "cv_profile.example.json"
P = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
OUT_ROOT = Path(os.getenv("DOCS_OUT_DIR") or ROOT / "applications")
NAME = P["name"]
CONTACT = " | ".join(P["contact"])
EXPERIENCE = P["experience"]                 # [{"key", "head", "when", "defaults": {"sales": [...], "analyst": [...]}}]
FIRST_KEY = EXPERIENCE[0]["key"]
BUZZWORDS = ("excited to", "passionate", "thrive", "leverage")

# ---------- Layout: Helvetica, ruled caps headings, hanging bullets, one page each ----------
F, FB = "Helvetica", "Helvetica-Bold"
name_s = ParagraphStyle("name", fontName=FB, fontSize=18, leading=22, alignment=TA_CENTER, spaceAfter=2)
contact_s = ParagraphStyle("contact", fontName=F, fontSize=9.5, leading=12, alignment=TA_CENTER, spaceAfter=4)
section_s = ParagraphStyle("section", fontName=FB, fontSize=10.5, leading=13, spaceBefore=7, spaceAfter=1)
body_s = ParagraphStyle("body", fontName=F, fontSize=9.5, leading=11.8)
role_s = ParagraphStyle("role", fontName=FB, fontSize=9.5, leading=11.8)
date_s = ParagraphStyle("date", fontName=F, fontSize=9.5, leading=11.8, alignment=TA_RIGHT)
bullet_s = ParagraphStyle("bullet", fontName=F, fontSize=9.5, leading=11.8, leftIndent=19, bulletIndent=9, spaceAfter=2.6)


def _esc(t):
    """Escape a bare & (spec text may be plain) but keep existing entities and <b> tags."""
    return re.sub(r"&(?!amp;|lt;|gt;|#)", "&amp;", t)


def _row(left, right, style):
    t = Table([[Paragraph(left, style), Paragraph(right, date_s)]], colWidths=["80%", "20%"])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    return t


def _section(title):
    return [Paragraph(title, section_s), HRFlowable(width="100%", thickness=0.8, color=colors.black, spaceBefore=1, spaceAfter=4)]


def _bullets(items):
    return [Paragraph(_esc(b), bullet_s, bulletText="•") for b in items]


def build_cv(spec, out):
    cv = spec.get("cv") or {}
    track = cv.get("track") or "analyst"
    doc = SimpleDocTemplate(str(out), pagesize=A4, topMargin=1.3 * cm, bottomMargin=1.2 * cm, leftMargin=1.25 * cm, rightMargin=1.25 * cm)
    st = [Paragraph(NAME, name_s), Paragraph(_esc(CONTACT), contact_s)]
    st += _section("PROFESSIONAL SUMMARY") + [Paragraph(_esc(cv["summary"]), body_s)]
    st += _section("EDUCATION")
    st += [_row(f"<b>{_esc(e['what'])}</b>" if i == 0 else _esc(e["what"]), e["when"], body_s) for i, e in enumerate(P["education"])]
    st += _section("WORK EXPERIENCE")
    for job in EXPERIENCE:
        st.append(_row(_esc(job["head"]), job["when"], role_s))
        st += _bullets(cv.get(job["key"]) or job["defaults"].get(track) or job["defaults"]["analyst"])
    st += _section("SKILLS &amp; INTERESTS")
    st += [Paragraph(_esc(line), body_s) for line in (cv.get("skills") or P["skills"].get(track) or P["skills"]["analyst"])]
    if P.get("extracurricular"):
        st += _section("EXTRACURRICULAR")
        for x in P["extracurricular"]:
            st.append(_row(_esc(x["head"]), x["when"], role_s))
            st += _bullets(x.get("bullets") or [])
    doc.build(st)
    return doc.page


def build_cover(spec, out):
    cov = spec.get("cover") or {}
    size, lead = 10, 13.4
    right = ParagraphStyle("r", fontName=F, fontSize=size, leading=lead, alignment=TA_RIGHT)
    left = ParagraphStyle("l", fontName=F, fontSize=size, leading=lead, alignment=TA_LEFT)
    just = ParagraphStyle("j", fontName=F, fontSize=size, leading=lead, alignment=TA_JUSTIFY, spaceAfter=9)
    doc = SimpleDocTemplate(str(out), pagesize=A4, topMargin=1.6 * cm, bottomMargin=1.6 * cm, leftMargin=1.9 * cm, rightMargin=1.9 * cm)
    st = [Paragraph(_esc(x), right) for x in [NAME] + P["letter_header"]] + [Spacer(1, 0.45 * cm)]
    st += [Paragraph(_esc(x), left) for x in (cov.get("recipient") or [spec["company"]])]
    d = date.today()
    nth = "th" if 11 <= d.day <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d.day % 10, "th")
    st += [Spacer(1, 0.35 * cm), Paragraph(f"{d.day}{nth} {d:%B %Y}", left), Spacer(1, 0.35 * cm),
           Paragraph(_esc(cov.get("greeting") or "Dear Hiring Manager,"), left), Spacer(1, 0.25 * cm)]
    st += [Paragraph(_esc(p), just) for p in cov["paragraphs"]]
    st += [Paragraph("Yours sincerely,", left), Spacer(1, 0.3 * cm), Paragraph(NAME, left)]
    doc.build(st)
    return doc.page


def check_text(spec):
    """Writing rules every CV and cover letter must follow."""
    blob = json.dumps(spec, ensure_ascii=False)
    problems = []
    if re.search(r",\s+and\b|\band,", blob):
        problems.append('has a comma before or after "and"')
    prose = " ".join([str((spec.get("cv") or {}).get("summary") or "")] + list((spec.get("cover") or {}).get("paragraphs") or []))
    if re.search(r"\s[–—-]\s", prose) or "—" in prose:
        problems.append("uses a dash as punctuation in the summary or cover letter")
    for w in BUZZWORDS:
        if re.search(rf"\b{w}", prose, re.I):
            problems.append(f'uses "{w}"')
    if re.search(r"(^|[.!?]\s+)Because\b", prose):
        problems.append('starts a sentence with "Because"')
    for rule in P.get("banned", []):           # profile-specific phrases, e.g. an outdated figure
        if re.search(rule["pattern"], blob, re.I):
            problems.append(rule["message"])
    return problems


def check_tailored(spec):
    """Every application's CV and cover letter are tailored to that role."""
    cv, cov, role = spec.get("cv") or {}, spec.get("cover") or {}, (spec.get("role") or "").strip()
    company = (spec.get("company") or "").strip()
    problems = []
    if not role or not company:
        problems.append("has no role or company")
    summary = cv.get("summary") or ""
    if not summary:
        problems.append("has no professional summary aimed at the role")
    elif role.lower() not in summary.lower() or company.lower() not in summary.lower():
        problems.append(f'summary doesn\'t end by naming the role and company ("Seeking a {role.lower()} role at {company}.")')
    if not cv.get(FIRST_KEY):
        problems.append(f'doesn\'t choose/reword the "{FIRST_KEY}" bullets for this role')
    if spec.get("cv_only"):   # the form has no cover letter field
        return problems
    paras = cov.get("paragraphs") or []
    if len(paras) < 4:
        problems.append("cover letter needs the full structure: story opening, why the role, why the company, practically, close")
    elif not any(role.lower() in p.lower() for p in paras[:3]):
        problems.append(f'cover letter doesn\'t name the role "{role}" near the start')
    # the company's FULL address: company, building/street lines, town, county + postcode, United Kingdom
    rec = [x.strip() for x in cov.get("recipient") or [] if x.strip()]
    if len(rec) < 4 or not re.search(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", " ".join(rec)) or rec[-1].lower() != "united kingdom":
        problems.append("cover letter needs the company's FULL address: company, street lines, town, postcode, then 'United Kingdom'")
    return problems


def main(path):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    problems = check_text(spec) + check_tailored(spec)
    if problems:
        print("NOT BUILT: the spec " + "; ".join(problems))
        sys.exit(2)
    folder = OUT_ROOT / str(date.today())
    folder.mkdir(parents=True, exist_ok=True)
    # Short names: some application sites reject long file names. One application per company per day keeps them unique.
    tag = re.sub(r"[^A-Za-z0-9]+", "_", spec["company"]).strip("_")[:20]
    who = re.sub(r"[^A-Za-z0-9]+", "_", NAME).strip("_")
    cv_out = folder / f"{who}_CV_{tag}.pdf"
    pages = build_cv(spec, cv_out)
    print(f"CV: {cv_out} ({pages} page{'s' if pages != 1 else ''}){'  <-- TOO LONG: trim bullets' if pages > 1 else ''}")
    if spec.get("cv_only"):
        return
    cl_out = folder / f"{who}_Cover_Letter_{tag}.pdf"
    cpages = build_cover(spec, cl_out)
    print(f"Cover letter: {cl_out} ({cpages} page{'s' if cpages != 1 else ''}){'  <-- TOO LONG: shorten paragraphs' if cpages > 1 else ''}")


if __name__ == "__main__":
    main(sys.argv[1])
