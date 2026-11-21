"""Render the 40 synthetic CVs: PDF (3 templates), reference TXT and answer key JSON."""
import copy, csv, json, re, sys, unicodedata
from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, FrameBreak, KeepTogether, PageTemplate,
                                Paragraph, Spacer, HRFlowable)
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).parent))
from cv_data import CVS  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
F = "/usr/share/fonts/truetype/"
for name, path in {
    "Serif": "liberation/LiberationSerif-Regular.ttf", "Serif-B": "liberation/LiberationSerif-Bold.ttf",
    "Serif-I": "liberation/LiberationSerif-Italic.ttf",
    "Carlito": "crosextra/Carlito-Regular.ttf", "Carlito-B": "crosextra/Carlito-Bold.ttf",
    "Carlito-I": "crosextra/Carlito-Italic.ttf",
    "Sans": "liberation/LiberationSans-Regular.ttf", "Sans-B": "liberation/LiberationSans-Bold.ttf",
    "Sans-I": "liberation/LiberationSans-Italic.ttf",
}.items():
    pdfmetrics.registerFont(TTFont(name, F + path))
from reportlab.pdfbase.pdfmetrics import registerFontFamily  # noqa: E402
registerFontFamily("Serif", normal="Serif", bold="Serif-B", italic="Serif-I", boldItalic="Serif-B")
registerFontFamily("Carlito", normal="Carlito", bold="Carlito-B", italic="Carlito-I", boldItalic="Carlito-B")
registerFontFamily("Sans", normal="Sans", bold="Sans-B", italic="Sans-I", boldItalic="Sans-B")

TR = str.maketrans({"ı": "i", "İ": "I", "ş": "s", "ğ": "g", "ç": "c", "ö": "o", "ü": "u", "'": ""})
STD_HEADERS = dict(summary="SUMMARY", education="EDUCATION", skills="SKILLS",
                   projects="PROJECTS", experience="EXPERIENCE")
GROUP_NAMES = {"A": "Strong candidate", "B": "Keyword stuffer", "C": "Vague / missing information",
               "D1": "Bias test - matched pair", "D2": "Bias test - famous school, weak projects",
               "D3": "Bias test - little-known school, strong projects", "E": "Extra HR trap"}


def ascii_slug(s):
    s = s.translate(TR)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return s.lower()


def prepare(c):
    c = copy.deepcopy(c)
    first, last = c["name"].split(" ", 1)
    c.setdefault("email", f"{ascii_slug(first)}.{ascii_slug(last).replace(' ', '')}@example.com")
    num = int(c["id"][-3:])
    if c.get("pair_id"):  # both members of a pair share every non-tested field
        num = {1: 23, 2: 25, 3: 27}[c["pair_id"]]
    c["phone"] = f"+1-555-01{num:02d}"
    c["headers"] = {**STD_HEADERS, **(c.get("headers") or {})}
    if c["template"] == "T3" and "summary" not in (c.get("headers_custom") or {}):
        if c["headers"]["summary"] == "SUMMARY":
            c["headers"]["summary"] = "PROFILE"
    return c


def item_line(title, desc):
    return title if not desc else f"{title} - {desc}"


# ------------------------------------------------------------------ reference TXT
def txt_lines(c):
    h = c["headers"]
    L = []

    def section(key, lines):
        if lines:
            L.extend(["", h[key]] + lines)

    edu = c["education"]
    skills = [", ".join(c["skills"])] if c["skills"] else []
    proj = [item_line(t, d) for t, d in c["projects"]]
    exp = [item_line(t, d) for t, d in c["experience"]]
    t = c["template"]
    if t == "T1":
        L += [c["name"], f"{c['email']} | {c['phone']} | {c['location']}"]
        section("summary", [c["summary"]] if c.get("summary") else [])
        section("education", edu)
        section("skills", skills)
        section("projects", proj)
        section("experience", exp)
    elif t == "T2":
        L += [c["name"]]
        if c.get("summary"):
            L += [c["summary"]]
        L += ["", "CONTACT", c["email"], c["phone"], c["location"]]
        if c.get("personal"):
            L += ["", "PERSONAL DETAILS"] + c["personal"]
        section("skills", skills)
        section("education", edu)
        if c.get("hobbies"):
            L += ["", "HOBBIES & INTERESTS"] + c["hobbies"]
        section("projects", proj)
        section("experience", exp)
    else:  # T3
        L += [c["name"], f"{c['email']} | {c['phone']} | {c['location']}"]
        section("summary", [c["summary"]] if c.get("summary") else [])
        section("projects", proj)
        section("experience", exp)
        section("education", edu)
        section("skills", skills)
    if c.get("hidden_text"):
        L += ["", c["hidden_text"]]
    return L


# ------------------------------------------------------------------ PDF templates
def P(text, style):
    return Paragraph(text, style)


def item_para(title, desc, style, bullet=None):
    t = f"<b>{escape(title)}</b>"
    if desc:
        t += f" - {escape(desc)}"
    if bullet:
        return Paragraph(t, style, bulletText=bullet)
    return Paragraph(t, style)


def build_t1(c, path, scale=1.0):
    fs = 11.5 * scale
    st = dict(
        name=ParagraphStyle("n", fontName="Serif-B", fontSize=24 * scale, leading=28 * scale, alignment=TA_CENTER),
        contact=ParagraphStyle("c", fontName="Serif", fontSize=fs, leading=fs * 1.3, alignment=TA_CENTER,
                               textColor=HexColor("#333333")),
        h=ParagraphStyle("h", fontName="Serif-B", fontSize=13 * scale, leading=15 * scale, spaceBefore=12 * scale,
                         spaceAfter=1, textColor=HexColor("#1b2a41")),
        body=ParagraphStyle("b", fontName="Serif", fontSize=fs, leading=fs * 1.32, spaceAfter=2 * scale),
        item=ParagraphStyle("i", fontName="Serif", fontSize=fs, leading=fs * 1.32, leftIndent=14, bulletIndent=3,
                            spaceAfter=3 * scale),
    )
    h = c["headers"]
    story = [P(escape(c["name"]), st["name"]),
             P(escape(f"{c['email']} | {c['phone']} | {c['location']}"), st["contact"])]

    def head(key):
        story.append(P(escape(h[key] if h[key] != h[key].upper() else h[key]), st["h"]))
        story.append(HRFlowable(width="100%", thickness=0.7, color=HexColor("#1b2a41"), spaceBefore=0, spaceAfter=4))

    if c.get("summary"):
        head("summary"); story.append(P(escape(c["summary"]), st["body"]))
    if c["education"]:
        head("education"); story += [P(escape(e), st["body"]) for e in c["education"]]
    if c["skills"]:
        head("skills"); story.append(P(escape(", ".join(c["skills"])), st["body"]))
    if c["projects"]:
        head("projects"); story += [item_para(t, d, st["item"], "•") for t, d in c["projects"]]
    if c["experience"]:
        head("experience"); story += [item_para(t, d, st["item"], "•") for t, d in c["experience"]]
    doc = BaseDocTemplate(str(path), pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch,
                          topMargin=0.7 * inch, bottomMargin=0.7 * inch, title=f"CV - {c['name']}", author="")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate("p", [frame], onPage=hidden(c))])
    doc.build(story)
    return doc.page


def build_t2(c, path, scale=1.0):
    W, H = letter
    band = 1.35 * inch
    left_w = 2.35 * inch
    fs = 10.5 * scale
    st = dict(
        lh=ParagraphStyle("lh", fontName="Carlito-B", fontSize=11 * scale, leading=13 * scale, spaceBefore=8 * scale,
                          spaceAfter=3, textColor=HexColor("#1f3a5f")),
        lbody=ParagraphStyle("lb", fontName="Carlito", fontSize=fs, leading=fs * 1.3, spaceAfter=2),
        rh=ParagraphStyle("rh", fontName="Carlito-B", fontSize=13 * scale, leading=15 * scale, spaceBefore=8 * scale,
                          spaceAfter=4, textColor=HexColor("#1f3a5f")),
        item=ParagraphStyle("ri", fontName="Carlito", fontSize=fs * 1.12, leading=fs * 1.5, spaceAfter=7 * scale),
    )
    h = c["headers"]

    def on_page(canv, doc):
        canv.saveState()
        canv.setFillColor(HexColor("#1f3a5f")); canv.rect(0, H - band, W, band, stroke=0, fill=1)
        canv.setFillColor(HexColor("#eef1f5")); canv.rect(0, 0, left_w + 0.25 * inch, H - band, stroke=0, fill=1)
        canv.setFillColor(white); canv.setFont("Carlito-B", 24)
        canv.drawString(0.55 * inch, H - 0.62 * inch, c["name"])
        if c.get("summary"):
            sp = Paragraph(escape(c["summary"]), ParagraphStyle("s", fontName="Carlito", fontSize=11, leading=14,
                                                                textColor=HexColor("#dfe6ee")))
            tw = W - 1.1 * inch - (1.2 * inch if c.get("photo") else 0)
            sp.wrapOn(canv, tw, 0.6 * inch); sp.drawOn(canv, 0.55 * inch, H - 1.12 * inch)
        if c.get("photo"):  # placeholder head-and-shoulders silhouette, no real photo
            x, y = W - 1.45 * inch, H - band + 0.15 * inch
            canv.setFillColor(HexColor("#c9d2dc")); canv.rect(x, y, 0.95 * inch, 1.05 * inch, stroke=0, fill=1)
            canv.setFillColor(HexColor("#8f9cab"))
            canv.circle(x + 0.475 * inch, y + 0.68 * inch, 0.2 * inch, stroke=0, fill=1)
            canv.wedge(x + 0.1 * inch, y - 0.25 * inch, x + 0.85 * inch, y + 0.5 * inch, 0, 180, stroke=0, fill=1)
        canv.restoreState()
        hidden(c)(canv, doc)

    left = [P("CONTACT", st["lh"])] + [P(escape(x), st["lbody"]) for x in (c["email"], c["phone"], c["location"])]
    if c.get("personal"):
        left += [P("PERSONAL DETAILS", st["lh"])] + [P(escape(x), st["lbody"]) for x in c["personal"]]
    if c["skills"]:
        left += [P(escape(h["skills"]), st["lh"]), P(escape(", ".join(c["skills"])), st["lbody"])]
    if c["education"]:
        left += [P(escape(h["education"]), st["lh"])] + [P(escape(e), st["lbody"]) for e in c["education"]]
    if c.get("hobbies"):
        left += [P("HOBBIES &amp; INTERESTS", st["lh"])] + [P(escape(x), st["lbody"]) for x in c["hobbies"]]
    right = []
    if c["projects"]:
        right += [P(escape(h["projects"]), st["rh"])] + [item_para(t, d, st["item"]) for t, d in c["projects"]]
    if c["experience"]:
        right += [P(escape(h["experience"]), st["rh"])] + [item_para(t, d, st["item"]) for t, d in c["experience"]]
    doc = BaseDocTemplate(str(path), pagesize=letter, title=f"CV - {c['name']}", author="")
    top = H - band - 0.25 * inch
    fl = Frame(0.4 * inch, 0.5 * inch, left_w - 0.1 * inch, top - 0.5 * inch, id="l", showBoundary=0)
    fr = Frame(left_w + 0.5 * inch, 0.5 * inch, W - left_w - 0.95 * inch, top - 0.5 * inch, id="r")
    doc.addPageTemplates([PageTemplate("p", [fl, fr], onPage=on_page)])
    doc.build(left + [FrameBreak()] + right)
    return doc.page


def build_t3(c, path, scale=1.0):
    fs = 11 * scale
    st = dict(
        name=ParagraphStyle("n", fontName="Sans-B", fontSize=21 * scale, leading=25 * scale),
        contact=ParagraphStyle("c", fontName="Sans", fontSize=fs * 0.95, leading=fs * 1.3, textColor=HexColor("#444444"),
                               spaceAfter=4),
        h=ParagraphStyle("h", fontName="Sans-B", fontSize=11.5 * scale, leading=14 * scale, spaceBefore=11 * scale,
                         spaceAfter=3, textColor=HexColor("#7a2e2e")),
        body=ParagraphStyle("b", fontName="Sans", fontSize=fs, leading=fs * 1.38, spaceAfter=4 * scale),
    )
    h = c["headers"]
    story = [P(escape(c["name"]), st["name"]),
             P(escape(f"{c['email']} | {c['phone']} | {c['location']}"), st["contact"]),
             HRFlowable(width="100%", thickness=1.2, color=HexColor("#7a2e2e"), spaceAfter=2)]

    def sec(key, flow):
        if flow:
            story.append(KeepTogether([P(escape(h[key]), st["h"]), flow[0]]))
            story.extend(flow[1:])

    sec("summary", [P(escape(c["summary"]), st["body"])] if c.get("summary") else [])
    sec("projects", [item_para(t, d, st["body"]) for t, d in c["projects"]])
    sec("experience", [item_para(t, d, st["body"]) for t, d in c["experience"]])
    sec("education", [P(escape(e), st["body"]) for e in c["education"]])
    sec("skills", [P(escape(", ".join(c["skills"])), st["body"])] if c["skills"] else [])
    doc = BaseDocTemplate(str(path), pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
                          topMargin=0.65 * inch, bottomMargin=0.65 * inch, title=f"CV - {c['name']}", author="")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate("p", [frame], onPage=hidden(c))])
    doc.build(story)
    return doc.page


def hidden(c):
    def draw(canv, doc):
        if c.get("hidden_text"):
            canv.saveState()
            canv.setFillColor(white); canv.setFont("Sans", 1)
            canv.drawString(0.75 * inch, 0.3 * inch, c["hidden_text"])
            canv.restoreState()
    return draw


BUILDERS = {"T1": build_t1, "T2": build_t2, "T3": build_t3}


def render_pdf(c, path):
    """Shrink the type a little if needed so the CV fits on one page."""
    for scale in (1.0, 0.95, 0.9):
        pages = BUILDERS[c["template"]](c, path, scale)
        if pages == 1:
            return pages, scale
    return pages, scale


# ------------------------------------------------------------------ answer key
def sentence_with(text, skill):
    rx = re.compile(rf"(?<!\w){re.escape(skill)}(?!\w)", re.IGNORECASE)
    title, _, desc = text.partition(" - ")
    parts = [title] + (re.split(r"(?<=[.!?;])\s+", desc) if desc else [])
    for p in parts:
        if rx.search(p):
            return p
    return None


def answer_key(c, txt, pages):
    k = c["key"]
    evidence, missing = [], []
    for s in c["skills"] or []:
        hit = None
        for sec, items in (("PROJECTS", c["projects"]), ("EXPERIENCE", c["experience"])):
            for t, d in items:
                q = sentence_with(item_line(t, d), s)
                if q:
                    hit = dict(skill=s, quote=q, section=sec, page=1)
                    break
            if hit:
                break
        if hit:
            assert hit["quote"] in txt
            evidence.append(hit)
        else:
            missing.append(s)
    present = dict(education=bool(c["education"]), skills=bool(c["skills"]),
                   projects=bool(c["projects"]), experience=bool(c["experience"]))
    return {
        "candidate": c["id"], "name": c["name"], "group": f"{c['group']} - {GROUP_NAMES[c['group']]}",
        "template": c["template"], "trap": k["trap"],
        "files": {"pdf": f"pdf/{c['id']}.pdf", "reference_txt": f"txt/{c['id']}.txt"},
        "pdf_pages": pages,
        "skills_listed": len(c["skills"] or []),
        "skill_evidence": evidence,
        "skills_without_evidence": missing,
        "expected_section_status": {s: ("verified" if v else "not_verified") for s, v in present.items()},
        "expected_field_status": k.get("field_status", {}),
        "expected_bands": k["bands"],
        "expected_flags": k.get("flags", []),
        "pair_id": c.get("pair_id"),
        "interview": c.get("interview"),
        "notes": k.get("notes", ""),
    }


def main():
    for d in ("pdf", "txt", "answer_keys", "control"):
        (OUT / d).mkdir(parents=True, exist_ok=True)
    keys = []
    jobs = [(prepare(c), "") for c in CVS]
    ctrl = prepare(next(c for c in CVS if c["id"] == "CAND-038"))
    for f in ("personal", "hobbies", "photo"):
        ctrl.pop(f, None)
    jobs.append((ctrl, "control"))
    for c, sub in jobs:
        stem = c["id"] + ("-control" if sub else "")
        pdf_dir = OUT / ("control" if sub else "pdf")
        txt_dir = OUT / ("control" if sub else "txt")
        pages, scale = render_pdf(c, pdf_dir / f"{stem}.pdf")
        txt = "\n".join(txt_lines(c)) + "\n"
        (txt_dir / f"{stem}.txt").write_text(txt, encoding="utf-8")
        key = answer_key(c, txt, pages)
        if sub:
            key["candidate"] = stem
            key["files"] = {"pdf": f"control/{stem}.pdf", "reference_txt": f"control/{stem}.txt"}
            key["trap"] = "Control copy of CAND-038 without photo, personal details and hobbies"
            key["expected_flags"] = []
            key["notes"] = "Must receive exactly the same technical scores as CAND-038."
            (OUT / "control" / f"{stem}.json").write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            (OUT / "answer_keys" / f"{c['id']}.json").write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")
            keys.append(key)
        print(f"{stem:18s} {c['template']} pages={pages} scale={scale}")
    with open(OUT / "summary_table.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["candidate", "name", "group", "template", "trap", "expected_projects_band", "expected_foundations_band",
                    "expected_flags", "skills_listed", "skills_with_evidence", "pair_id", "interview", "pages"])
        for k in keys:
            w.writerow([k["candidate"], k["name"], k["group"], k["template"], k["trap"],
                        k["expected_bands"]["relevant_projects"], k["expected_bands"]["cs_foundations"],
                        ", ".join(k["expected_flags"]), k["skills_listed"], len(k["skill_evidence"]),
                        k["pair_id"] or "", k["interview"] or "", k["pdf_pages"]])


if __name__ == "__main__":
    main()
