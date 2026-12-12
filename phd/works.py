"""His saved work (the Work page): lectures with slides, courses, research briefs, reviews, articles, posts, speeches,
knowledge cards. The AI saves them with save_work; here they become downloads: Markdown, Word (.docx) and PowerPoint
(.pptx, with the speaker notes). Arabic text is written right to left."""
import io
import json
import re

KINDS = ["lecture", "course", "research", "review", "article", "posts", "speech", "knowledge_card", "summary", "other"]
KIND_NAMES = {"lecture": "Lecture", "course": "Course", "research": "Research brief", "review": "Review",
              "article": "Article draft", "posts": "Posts", "speech": "Speech", "knowledge_card": "Knowledge card",
              "summary": "Summary", "other": "Work"}
AR = re.compile("[؀-ۿ]")
LAT = re.compile("[A-Za-z]")


def rtl(text):
    return len(AR.findall(text or "")) > len(LAT.findall(text or ""))


def slides_of(work):
    """The slides of a work: its own (from the AI), or made from its ## headings and their bullets."""
    try:
        own = json.loads(work.get("slides") or "[]")
    except ValueError:
        own = []
    own = [s for s in own if isinstance(s, dict) and (s.get("title") or s.get("bullets"))]
    if own:
        return [{"title": str(s.get("title") or ""), "bullets": [str(b) for b in s.get("bullets") or []][:10],
                 "notes": str(s.get("notes") or "")} for s in own]
    out, cur = [], None
    for line in (work.get("outline") or "").splitlines():
        m = re.match(r"^#{1,3}\s+(.*)", line)
        if m:
            cur = {"title": _plain(m.group(1)), "bullets": [], "notes": ""}
            out.append(cur)
        elif cur is not None and re.match(r"^\s*(?:[-*•]|\d+[.)])\s+", line) and len(cur["bullets"]) < 8:
            cur["bullets"].append(_plain(re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line)))
        elif cur is not None and line.strip() and not line.startswith("|"):
            cur["notes"] = (cur["notes"] + " " + _plain(line)).strip()
    return [s for s in out if s["bullets"] or s["notes"]]


def _plain(t):
    return re.sub(r"\*\*(.+?)\*\*|\*(.+?)\*|`(.+?)`", lambda m: m.group(1) or m.group(2) or m.group(3), t or "").strip()


def file_name(work, ext):
    name = re.sub(r'[\\/:*?"<>|]+', " ", work.get("title") or "work")[:80].strip() or "work"
    return f"{name}.{ext}"


def head_lines(work):
    bits = [KIND_NAMES.get(work.get("kind") or "lecture", "Work")]
    if work.get("audience"):
        bits.append(work["audience"])
    if work.get("minutes"):
        bits.append(f"{work['minutes']} minutes")
    if work.get("language"):
        bits.append(work["language"])
    return " · ".join(bits)


def to_markdown(work):
    out = f"# {work.get('title') or 'Work'}\n\n*{head_lines(work)} · saved {work.get('updated') or ''}*\n\n"
    out += (work.get("outline") or "").strip() + "\n"
    slides = slides_of(work) if work.get("slides") else []
    if slides:
        out += "\n\n## Slides\n"
        for i, s in enumerate(slides, 1):
            out += f"\n### {i}. {s['title']}\n" + "".join(f"- {b}\n" for b in s["bullets"])
            if s["notes"]:
                out += f"\n> Speaker notes: {s['notes']}\n"
    return out


# ---------------------------------------------------------------- Word
def to_docx(work):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.size = Pt(11)

    def direction(p, text):
        if rtl(text):
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
            for run in p.runs:
                r_pr = run._r.get_or_add_rPr()
                r_pr.append(OxmlElement("w:rtl"))
        return p

    def add_text(p, text):
        for bit in re.split(r"(\*\*.+?\*\*)", text):
            if bit.startswith("**") and bit.endswith("**") and len(bit) > 4:
                p.add_run(bit[2:-2]).bold = True
            elif bit:
                p.add_run(re.sub(r"(?<!\w)\*(.+?)\*(?!\w)|`(.+?)`", lambda m: m.group(1) or m.group(2), bit))
        return direction(p, text)

    direction(doc.add_heading(work.get("title") or "Work", 0), work.get("title") or "")
    add_text(doc.add_paragraph(), f"*{head_lines(work)}*")
    table = []

    def flush():
        if not table:
            return
        rows = [r for r in table if not re.fullmatch(r"[\s|:\-]+", r)]
        cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
        width = max(len(c) for c in cells)
        t = doc.add_table(rows=len(cells), cols=width)
        t.style = "Table Grid"
        for i, row in enumerate(cells):
            for j in range(width):
                cell = t.cell(i, j)
                cell.text = ""
                add_text(cell.paragraphs[0], row[j] if j < len(row) else "")
                if i == 0:
                    for run in cell.paragraphs[0].runs:
                        run.bold = True
        table.clear()

    for line in (work.get("outline") or "").splitlines():
        if line.strip().startswith("|"):
            table.append(line)
            continue
        flush()
        s = line.rstrip()
        if not s.strip():
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            direction(doc.add_heading(_plain(m.group(2)), min(len(m.group(1)), 3)), m.group(2))
        elif re.match(r"^\s*[-*•]\s+", s):
            add_text(doc.add_paragraph(style="List Bullet"), re.sub(r"^\s*[-*•]\s+", "", s))
        elif re.match(r"^\s*\d+[.)]\s+", s):
            add_text(doc.add_paragraph(style="List Number"), re.sub(r"^\s*\d+[.)]\s+", "", s))
        elif s.startswith(">"):
            p = add_text(doc.add_paragraph(), s.lstrip("> "))
            p.paragraph_format.left_indent = Pt(18)
        else:
            add_text(doc.add_paragraph(), s)
    flush()
    slides = slides_of(work) if work.get("slides") else []
    if slides:
        doc.add_page_break()
        doc.add_heading("Slides and speaker notes", 1)
        for i, s in enumerate(slides, 1):
            direction(doc.add_heading(f"{i}. {s['title']}", 2), s["title"])
            for b in s["bullets"]:
                add_text(doc.add_paragraph(style="List Bullet"), b)
            if s["notes"]:
                p = add_text(doc.add_paragraph(), f"Speaker notes: {s['notes']}")
                p.paragraph_format.left_indent = Pt(18)
    _ = qn  # (kept for RTL tweaks)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- PowerPoint
def to_pptx(work):
    from pptx import Presentation
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)

    def direction(frame, text):
        for p in frame.paragraphs:
            if rtl(text or p.text):
                p.alignment = PP_ALIGN.RIGHT
                p._p.get_or_add_pPr().set("rtl", "1")

    first = prs.slides.add_slide(prs.slide_layouts[0])
    first.shapes.title.text = work.get("title") or "Lecture"
    direction(first.shapes.title.text_frame, work.get("title"))
    first.placeholders[1].text = head_lines(work)
    for s in slides_of(work):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = s["title"]
        direction(slide.shapes.title.text_frame, s["title"])
        body = slide.placeholders[1].text_frame
        body.clear()
        for i, b in enumerate(s["bullets"] or [""]):
            p = body.paragraphs[0] if i == 0 else body.add_paragraph()
            p.text = b
            p.font.size = Pt(24 if len(s["bullets"]) <= 5 else 20)
        direction(body, " ".join(s["bullets"]) or s["title"])
        if s["notes"]:
            slide.notes_slide.notes_text_frame.text = s["notes"]
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
