r"""Reading a paper the cheapest correct way (no AI here) - the same rules as Other Code\phd_ingest.py:
the text inside PDF / Word / PowerPoint / Excel / text files is taken from the file; scanned pages, pictures and
pages with a broken text layer are listed for OCR; blank pages are left out; ID files are refused by name.

plan_file(path) -> (status, note, parts). Each part: label, method (text / ocr / blank), why, src, text.
"""
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NEVER = re.compile(r"هوية|هويه|جواز|تأشيرة|تاشيرة|اقامة|إقامة|رخصة.?قيادة|كلمة.?(السر|المرور)|passport|emirates.?id|"
                   r"\bid.?card|identity.?card|\bvisa\b|residence.?permit|driving.?licen[cs]e|password|passwd", re.I)
NOT_PAPERS = {"desktop.ini", "thumbs.db", ".ds_store"}   # system files, not papers
PICS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp"}
PLAIN = {".txt", ".csv", ".md"}
MIN_PIC_BYTES, MIN_PIC_PIXELS = 60_000, 700             # smaller pictures inside Word / PowerPoint are logos and stamps
SECTION_CHARS = 4000                                    # Word / text files are cut into parts of about this size

AR = re.compile("[ء-ي]")
PRES = re.compile("[ﭐ-﷿ﹰ-ﻼ]")       # Arabic "presentation forms": a broken text layer
LAT = re.compile("[A-Za-zÀ-ɏ]")
GRK = re.compile("[Ͱ-Ͽ]")
CYR = re.compile("[Ѐ-ӿ]")
MOJI = re.compile("[À-ÿ]")
BAD = re.compile("[�-]")
WORDISH = re.compile(r"^[(\[\"'“‘]?([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’.-]{0,24}|\d[\d.,/:-]*)[.,;:)\]\"'”’!?]*$")
ES = set("de la el que los las del por con para una se al como su sus este esta sobre entre".split())
EN = set("the and of to in is for that with by this shall be are on as or any".split())
DARK = bytes(1 if i < 200 else 0 for i in range(256))


def norm_ar(s):
    """For searching: no Arabic vowel marks or tatweel, one kind of alef, ة=ه, ى=ي, lower case."""
    s = re.sub("[ً-ٰٟـ]", "", s or "")
    return s.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"})).lower()


def tidy(t):
    if PRES.search(t):
        t = unicodedata.normalize("NFKC", t)            # a few glyph-form letters back to normal Arabic letters
    t = "\n".join(line.rstrip() for line in t.splitlines())
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def letters(t):
    return len(AR.findall(t)) + len(PRES.findall(t)) + len(LAT.findall(t)) + len(GRK.findall(t)) + len(CYR.findall(t))


def language(t):
    """(languages, needs English translation) - from the letters and the common small words."""
    counts = {"Arabic": len(AR.findall(t)), "Greek": len(GRK.findall(t)), "Russian": len(CYR.findall(t))}
    lat = len(LAT.findall(t))
    if lat:
        words = re.findall(r"[a-záéíóúñü]+", t.lower())
        es, en = sum(w in ES for w in words), sum(w in EN for w in words)
        counts["Spanish" if es >= 5 and es > 1.5 * en else "English"] = lat
    langs = [k for k, v in sorted(counts.items(), key=lambda kv: -kv[1]) if v >= 40]
    if not langs:
        return "English", False                         # numbers, a few words
    total = sum(counts.values())
    # translate when a non-English language is a real part of the page, not a few Greek / Arabic words in English
    return " + ".join(langs), any(x != "English" and counts[x] >= 0.15 * total for x in langs)


def looks_reversed(t):
    """Arabic stored back to front: words end in 'لا' instead of starting with 'ال'."""
    words = re.findall("[ء-ي]{3,}", t)
    return len(words) >= 30 and sum(w.endswith("لا") for w in words) > 2 * max(1, sum(w.startswith("ال") for w in words))


def word_ratio(t):
    toks = t.split()
    return sum(1 for w in toks if WORDISH.match(w)) / max(1, len(toks))


def dark_share(pix):
    return bytes(pix.samples).translate(DARK).count(1) / max(1, pix.width * pix.height)


def is_blank(page):
    import pymupdf
    return dark_share(page.get_pixmap(matrix=pymupdf.Matrix(0.5, 0.5), colorspace=pymupdf.csGRAY)) < 0.0005


def image_cover(page):
    import pymupdf
    area = abs(page.rect)
    if not area:
        return 0.0
    return min(1.0, sum(abs(pymupdf.Rect(i["bbox"]) & page.rect) for i in page.get_image_info()) / area)


def page_jpeg(page, long_side=1800):
    import pymupdf
    zoom = min(long_side / max(page.rect.width, page.rect.height), 4.0)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csRGB, alpha=False)
    return pix.tobytes("jpeg", jpg_quality=80)


MIN_FIG_SHARE, MIN_FIG_SIDE = 0.05, 60   # a picture on a text page is read when it covers 5% of the page and is at
                                          # least 60 pt (2 cm) on both sides; smaller ones are logos and icons


def page_pictures(page):
    """The pictures on a page that may hold something to read (charts, tables, scanned bits), top to bottom."""
    import pymupdf
    area = abs(page.rect)
    out = []
    for info in page.get_image_info():
        r = pymupdf.Rect(info["bbox"]) & page.rect
        if r.is_empty or r.width < MIN_FIG_SIDE or r.height < MIN_FIG_SIDE or abs(r) < MIN_FIG_SHARE * area:
            continue
        if any(abs(r & o) > 0.8 * min(abs(r), abs(o)) for o in out):
            continue                                    # the same picture twice, or one inside another
        pix = page.get_pixmap(matrix=pymupdf.Matrix(0.5, 0.5), clip=r, colorspace=pymupdf.csGRAY)
        if dark_share(pix) < 0.002:
            continue                                    # an empty (white) box
        out.append(r)
    return sorted(out, key=lambda r: (round(r.y0), r.x0))


def clip_of(where):
    """'3:10.0,20.0,300.0,400.0' -> (page index, the picture's rectangle)."""
    import pymupdf
    no, _, box = where.partition(":")
    return int(no), pymupdf.Rect(*(float(x) for x in box.split(",")))


def clip_jpeg(page, rect, long_side=1600):
    """One picture of a page, cut out and enlarged for the AI."""
    import pymupdf
    zoom = min(long_side / max(rect.width, rect.height, 1), 6.0)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=rect, colorspace=pymupdf.csRGB, alpha=False)
    return pix.tobytes("jpeg", jpg_quality=85)


def sections(text, size=SECTION_CHARS):
    out, cur = [], ""
    for line in text.splitlines():
        if cur and len(cur) + len(line) > size:
            out.append(cur.strip())
            cur = ""
        cur += line + "\n"
        while len(cur) > size * 2:                      # one giant line
            out.append(cur[:size])
            cur = cur[size:]
    if cur.strip():
        out.append(cur.strip())
    return [s for s in out if s]


# ---------------------------------------------------------------- reading each kind of file (no AI here)

def skip_reason(rel, extra):
    if Path(rel).name.lower() in NOT_PAPERS or Path(rel).name.startswith("~$"):
        return "a system or temporary file, not a paper"
    if NEVER.search(rel):
        return "ID / passport / visa / password file - never read or sent"
    low = rel.lower()
    for s in extra:
        if s in low:
            return f"listed in skip.txt ({s})"
    return ""


def plan_pdf_page(page):
    """(method, why, text). method: text = use the PDF's own text, ocr = send the picture, blank = nothing on it."""
    t = page.get_text()
    ar, pres, lat = len(AR.findall(t)), len(PRES.findall(t)), len(LAT.findall(t))
    n = letters(t)
    if n < 40:
        return ("blank", "blank page", "") if is_blank(page) else ("ocr", "scanned page (no text inside)", "")
    if pres > 20 and pres > 0.2 * (ar + pres):
        return "ocr", "Arabic text inside the PDF is broken (glyph forms)", ""
    if len(MOJI.findall(t)) > 0.3 * n or len(BAD.findall(t)) > 0.05 * len(t) or "(cid:" in t:
        return "ocr", "text inside the PDF is garbled", ""
    if ar >= 200 and looks_reversed(t):
        return "ocr", "Arabic text inside the PDF is back to front", ""
    cover = image_cover(page)
    if cover > 0.7:
        if ar > lat:
            return "ocr", "scan with the scanner's own Arabic text (often wrong)", ""
        if word_ratio(t) < 0.5:
            return "ocr", "scan with poor scanner text", ""
        return "text", "scan with good scanner text", tidy(t)
    if cover > 0.4 and n < 400:
        return "ocr", "most of the page is a picture", ""
    return "text", "text inside the PDF", tidy(t)


def big_picture(data, ext):
    """True for a picture big enough to be a scanned paper (not a logo)."""
    import pymupdf
    if len(data) < MIN_PIC_BYTES or ext not in PICS:
        return False
    try:
        with pymupdf.open(stream=data, filetype=ext.lstrip(".")) as d:
            info = d[0].get_image_info()
            w, h = (info[0]["width"], info[0]["height"]) if info else (d[0].rect.width, d[0].rect.height)
            return max(w, h) >= MIN_PIC_PIXELS and not is_blank(d[0])
    except Exception:
        return False


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def w_par(p):
    out = []
    for n in p.iter():
        if n.tag == W + "t":
            out.append(n.text or "")
        elif n.tag == W + "tab":
            out.append("\t")
        elif n.tag in (W + "br", W + "cr"):
            out.append("\n")
    return "".join(out)


def docx_text(z):
    xml = z.read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"<mc:Fallback\b.*?</mc:Fallback>", "", xml, flags=re.S)   # text boxes are stored twice
    body = ET.fromstring(xml).find(W + "body")
    lines = []
    for el in (body if body is not None else []):
        if el.tag == W + "p":
            lines.append(w_par(el))
        elif el.tag == W + "tbl":
            for tr in el.findall(W + "tr"):
                cells = [" ".join(w_par(p) for p in tc.iter(W + "p")).strip() for tc in tr.findall(W + "tc")]
                lines.append(" | ".join(cells))
        else:
            lines.extend(w_par(p) for p in el.iter(W + "p"))
    return "\n".join(lines)


def pptx_slides(z):
    """Slide texts in the order PowerPoint shows them."""
    names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                   key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
    try:
        rels = z.read("ppt/_rels/presentation.xml.rels").decode("utf-8", "replace")
        target = {m.group(1): "ppt/" + m.group(2).lstrip("/").removeprefix("ppt/")
                  for m in re.finditer(r'<Relationship\b[^>]*?Id="([^"]+)"[^>]*?Target="([^"]+)"', rels)}
        order = [target.get(r) for r in re.findall(r'<p:sldId\b[^>]*?r:id="([^"]+)"',
                                                    z.read("ppt/presentation.xml").decode("utf-8", "replace"))]
        if order and all(n in names for n in order):
            names = order
    except KeyError:
        pass                                            # no presentation.xml: number order
    out = []
    for n in names:
        xml = z.read(n).decode("utf-8", "replace")
        paras = [" ".join(re.findall(r"<a:t>([^<]*)</a:t>", p)) for p in re.findall(r"<a:p>.*?</a:p>", xml, re.S)]
        out.append("\n".join(x for x in paras if x.strip()))
    return out


def text_parts(chunks, why, label):
    parts = []
    for i, t in enumerate(chunks, 1):
        t = tidy(t)
        if letters(t) < 3:
            continue
        lab = label(i, len(chunks))
        parts.append({"label": lab, "method": "text", "why": why, "src": "", "text": t})
    return parts


def zip_pictures(z, folder):
    parts = []
    for n in sorted(z.namelist()):
        if n.startswith(folder) and big_picture(z.read(n), Path(n).suffix.lower()):
            parts.append({"label": f"picture {len(parts) + 1} ({Path(n).name})", "method": "ocr",
                          "why": "picture inside the file", "src": "zip:" + n, "text": ""})
    return parts


def excel_sheets(path, ext):
    """[(sheet name, [row as 'a | b | c'])] of an Excel file (values, not formulas)."""
    out = []
    if ext == ".xls":
        import xlrd
        book = xlrd.open_workbook(str(path))
        for sh in book.sheets():
            out.append((sh.name, [" | ".join(str(c.value).strip() for c in sh.row(r) if str(c.value).strip())
                                  for r in range(sh.nrows)]))
    else:
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for sh in book.worksheets:
            rows = []
            for row in sh.iter_rows(values_only=True):
                cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if cells:
                    rows.append(" | ".join(cells))
            out.append((sh.title, rows))
        book.close()
    return [(name, [x for x in rows if x]) for name, rows in out if any(rows)]


def plan_file(path):
    """(status, note, parts) for one file. No AI, nothing written."""
    import pymupdf
    ext = path.suffix.lower()
    if path.stat().st_size == 0:
        return "skipped", "empty file (0 bytes)", []
    if ext == ".pdf":
        with pymupdf.open(path) as doc:
            if doc.needs_pass:
                return "skipped", "PDF is locked with a password", []
            parts = []
            for page in doc:
                method, why, text = plan_pdf_page(page)
                parts.append({"label": f"page {page.number + 1}", "method": method, "why": why,
                              "src": f"page:{page.number}", "text": text})
                if method == "text" and image_cover(page) <= 0.7:   # text AND pictures: both are read
                    for k, r in enumerate(page_pictures(page), 1):
                        parts.append({"label": f"page {page.number + 1} picture {k}", "method": "ocr",
                                      "why": "picture on a page with text (the text itself is taken from the PDF)",
                                      "src": f"clip:{page.number}:{r.x0:.1f},{r.y0:.1f},{r.x1:.1f},{r.y1:.1f}",
                                      "text": ""})
            return "todo", f"{doc.page_count} pages", parts
    if ext in PICS:
        with pymupdf.open(path) as doc:
            parts = []
            for i in range(doc.page_count):
                blank = is_blank(doc[i])
                parts.append({"label": f"picture {i + 1}" if doc.page_count > 1 else "picture",
                              "method": "blank" if blank else "ocr", "why": "blank picture" if blank else "picture",
                              "src": f"page:{i}", "text": ""})
            return "todo", "picture", parts
    if ext in (".docx", ".pptx"):
        try:
            z = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            return "skipped", f"not a real {ext} file (damaged or an old format with a new name)", []
        with z:
            if ext == ".docx":
                text = docx_text(z) if "word/document.xml" in z.namelist() else ""
                parts = text_parts(sections(text), "text inside the Word file",
                                   lambda i, n: f"part {i} of {n}" if n > 1 else "text")
                parts += zip_pictures(z, "word/media/")
            else:
                slides = pptx_slides(z)
                parts = [p for i, s in enumerate(slides, 1)
                         for p in text_parts([s], "text on the slide", lambda _i, _n, i=i: f"slide {i}")]
                parts += zip_pictures(z, "ppt/media/")
        return "todo", ext[1:], parts
    if ext in (".xlsx", ".xlsm", ".xls"):
        parts = []
        for sheet, lines in excel_sheets(path, ext):
            chunks = sections("\n".join(lines))
            parts += text_parts(chunks, "cells of the spreadsheet",
                                lambda i, n, sheet=sheet: f"sheet {sheet}" + (f" part {i}" if n > 1 else ""))
        return "todo", "spreadsheet", parts
    if ext in (".doc", ".ppt", ".rtf", ".odt"):
        return "skipped", f"old {ext} format: open it in Word / PowerPoint and save it as .docx / .pptx / .pdf", []
    if ext in PLAIN:
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "utf-16", "cp1256", "latin-1"):
            try:
                text = raw.decode(enc)
                if enc != "utf-16" or raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                    break
            except UnicodeDecodeError:
                continue
        return "todo", "text file", text_parts(sections(text), "plain text file",
                                               lambda i, n: f"part {i} of {n}" if n > 1 else "text")
    return "skipped", f"no reader for {ext or 'files without an extension'} files", []
