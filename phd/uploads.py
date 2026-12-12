"""Files attached to a question: PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx), pictures and plain text.

They are kept in DATA_DIR/uploads (never on GitHub) and sent to the AI with the question. The AI first
judges each file: a document for his research is used (and can be cited as [A<n>]); anything else is
set aside and not sent again. Identity documents are refused by their name, as in phd_ingest.py.
"""
import base64
import io
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from xml.etree import ElementTree

import config
import store

KINDS = {".pdf": "pdf", ".docx": "word", ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
         ".gif": "image", ".txt": "text", ".md": "text", ".csv": "text", ".eml": "text", ".pptx": "slides",
         ".xlsx": "sheet", ".xlsm": "sheet"}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
KIND_NAMES = {"pdf": "PDF", "word": "Word document", "image": "picture", "text": "text file", "slides": "PowerPoint",
              "sheet": "Excel sheet"}
NEVER = re.compile(r"هوية|هويه|جواز|تأشيرة|تاشيرة|اقامة|إقامة|رخصة.?قيادة|كلمة.?(السر|المرور)|passport|emirates.?id|"
                   r"\bid.?card|identity.?card|\bvisa\b|residence.?permit|driving.?licen[cs]e|password|passwd", re.I)
MAX_FILES = 8                      # files with one question
MAX_TEXT = 150_000                 # (old: the letters of a Word / text file sent at once; see part_size())
SEND_FILES_PER_TURN = 6            # newest usable files sent again with later questions of the chat


class UploadError(ValueError):
    pass


def folder():
    path = config.DATA_DIR / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


# --- reading what is inside ------------------------------------------------------------------------------
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def docx_text(data):
    """The text of a .docx: paragraphs in order (also in tables), deleted text left out."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as err:
        raise UploadError("This Word file could not be opened (is it a real .docx?).") from err
    xml = re.sub(rb"<mc:Fallback\b.*?</mc:Fallback>", b"", xml, flags=re.S)  # text boxes would come twice
    lines = []
    for p in ElementTree.fromstring(xml).iter(_W + "p"):
        parts = []
        for el in p.iter():
            if el.tag == _W + "t" and el.text:
                parts.append(el.text)
            elif el.tag in (_W + "tab",):
                parts.append("\t")
            elif el.tag in (_W + "br", _W + "cr"):
                parts.append("\n")
        line = "".join(parts).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def slides_text(data):
    """The text of a .pptx, slide by slide."""
    import reader
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            slides = reader.pptx_slides(z)
    except (zipfile.BadZipFile, KeyError) as err:
        raise UploadError("This PowerPoint file could not be opened (is it a real .pptx?).") from err
    return "\n\n".join(f"=== Slide {i} ===\n{t}" for i, t in enumerate(slides, 1) if t.strip())


def sheet_text(data):
    """The values of an .xlsx, sheet by sheet, a row per line (cells joined with |)."""
    import reader
    try:
        sheets = reader.excel_sheets(io.BytesIO(data), ".xlsx")
    except Exception as err:
        raise UploadError("This Excel file could not be opened (is it a real .xlsx?).") from err
    return "\n\n".join(f"=== Sheet: {name} ===\n" + "\n".join(rows) for name, rows in sheets)


def pdf_text(data):
    """A PDF's own text with [page N] marks, when most pages have good text; "" for a scan (sent as it is)."""
    import pymupdf
    import reader
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as err:
        raise UploadError("This PDF could not be opened.") from err
    pages, scans = [], 0
    with doc:
        for i, page in enumerate(doc, 1):
            method, _why, text = reader.plan_pdf_page(page)
            if method == "text":
                pages.append(f"[page {i}]\n{text.strip()}")
            elif method == "ocr":
                scans += 1
                pages.append(f"[page {i}: a scanned page - not in this text]")
    good = len(pages) - scans
    return "\n\n".join(pages) if good and scans <= 0.2 * (good + scans) else ""


def plain_text(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    for codec in ("utf-8-sig", "cp1256"):  # cp1256 = Arabic Windows
        try:
            return data.decode(codec)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _looks_like(ext, data):
    return {".pdf": data[:5] == b"%PDF-", ".png": data[:8] == b"\x89PNG\r\n\x1a\n", ".jpg": data[:3] == b"\xff\xd8\xff",
            ".jpeg": data[:3] == b"\xff\xd8\xff", ".gif": data[:4] == b"GIF8",
            ".webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP", ".docx": data[:2] == b"PK",
            ".pptx": data[:2] == b"PK", ".xlsx": data[:2] == b"PK", ".xlsm": data[:2] == b"PK"}.get(ext, True)


# --- saving ----------------------------------------------------------------------------------------------
def save(name, data):
    """Checks and keeps one uploaded file (not yet tied to a chat). Returns its info for the page."""
    name = Path(str(name or "").replace("\\", "/")).name.strip()[:200] or "file"
    ext = Path(name).suffix.lower()
    if NEVER.search(name):
        raise UploadError("Identity documents and password files are never sent to the AI (by their name).")
    if ext not in KINDS:
        raise UploadError(f"{ext or 'This file type'} cannot be read. Attach a PDF, a Word file (.docx), "
                          "a PowerPoint (.pptx), an Excel file (.xlsx), a picture (JPG, PNG, WEBP) or a text file.")
    if not data:
        raise UploadError("The file is empty.")
    if len(data) > config.UPLOAD_MAX_MB * 1024 * 1024:
        raise UploadError(f"The file is too big: the most is {config.UPLOAD_MAX_MB} MB.")
    if not _looks_like(ext, data):
        raise UploadError(f"This file is not really a {ext} file.")
    kind = KINDS[ext]
    text = ""
    if kind == "word":
        text = docx_text(data)
    elif kind == "text":
        text = plain_text(data)
    elif kind == "slides":
        text = slides_text(data)
    elif kind == "sheet":
        text = sheet_text(data)
    elif kind == "pdf":
        text = pdf_text(data)                           # "" = a scan: the PDF itself goes to the AI
    if kind in ("word", "text", "slides", "sheet") and not text.strip():
        raise UploadError("There is no text in this file.")
    with store.db() as con:
        cur = con.execute("INSERT INTO uploads(name, kind, size, text, status, created) VALUES(?, ?, ?, ?, 'new', ?)",
                          (name, kind, len(data), text[:config.ATTACH_TEXT_MAX_CHARS], store.now()))
        upload_id = cur.lastrowid
        path = folder() / f"{upload_id}{ext}"
        path.write_bytes(data)
        con.execute("UPDATE uploads SET path=? WHERE id=?", (path.name, upload_id))
    return info(get(upload_id))


def get(upload_id):
    with store.db() as con:
        r = con.execute("SELECT * FROM uploads WHERE id=?", (upload_id,)).fetchone()
    return dict(r) if r else None


def file_path(u):
    return folder() / u["path"] if u and u["path"] else None


def info(u):
    """What the page shows about a file."""
    return {"id": u["id"], "ref": f"A{u['id']}", "name": u["name"], "kind": u["kind"], "size": u["size"],
            "status": u["status"], "reason": u["reason"] or ""}


def attach(ids, chat_id):
    """Ties the files of a question to its chat. Each must exist and be new or already in this chat."""
    ids = list(dict.fromkeys(int(i) for i in ids or []))
    if len(ids) > MAX_FILES:
        raise UploadError(f"At most {MAX_FILES} files with one question.")
    rows = []
    with store.db() as con:
        for upload_id in ids:
            r = con.execute("SELECT * FROM uploads WHERE id=?", (upload_id,)).fetchone()
            if not r or (r["chat_id"] is not None and r["chat_id"] != chat_id):
                raise UploadError("One of the files is no longer there. Attach it again.")
            rows.append(dict(r))
        total = sum(r["size"] for r in rows)
        if total > config.UPLOAD_MAX_MB * 2 * 1024 * 1024:
            raise UploadError(f"The files are too big together: the most is {config.UPLOAD_MAX_MB * 2} MB.")
        con.executemany("UPDATE uploads SET chat_id=? WHERE id=?", [(chat_id, r["id"]) for r in rows])
    for r in rows:
        r["chat_id"] = chat_id
    return rows


def for_chat(chat_id):
    with store.db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM uploads WHERE chat_id=? ORDER BY id", (chat_id,))]


def judge(upload_id, chat_id, usable, reason):
    """The AI's verdict: used, or set aside (then it is not sent again)."""
    with store.db() as con:
        n = con.execute("UPDATE uploads SET status=?, reason=? WHERE id=? AND chat_id=?",
                        ("used" if usable else "ignored", str(reason or "")[:300], upload_id, chat_id)).rowcount
    return n > 0


def _remove(rows):
    with store.db() as con:
        for r in rows:
            path = file_path(r)
            if path:
                path.unlink(missing_ok=True)
            con.execute("DELETE FROM uploads WHERE id=?", (r["id"],))


def delete_unattached(upload_id):
    u = get(upload_id)
    if not u or u["chat_id"] is not None:
        return False
    _remove([u])
    return True


def delete_for_chat(chat_id):
    _remove(for_chat(chat_id))


def cleanup():
    """Files that were uploaded but never sent with a question (older than a day) are deleted."""
    cutoff = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
    with store.db() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM uploads WHERE chat_id IS NULL AND created < ?", (cutoff,))]
    _remove(rows)
    return len(rows)


def ref_label(upload_id):
    u = get(upload_id)
    if not u:
        return None
    return {"name": u["name"], "label": "attached " + KIND_NAMES.get(u["kind"], "file"), "file": u["name"]}


# --- what the AI gets ------------------------------------------------------------------------------------
def head(u):
    return (f"[Attachment A{u['id']}: “{u['name']}” ({KIND_NAMES.get(u['kind'], 'file')}, "
            f"{max(1, round(u['size'] / 1024))} KB)]")


def parts(u):
    """The content parts for the AI: a label, then the file itself (PDF / picture) or its text."""
    label = {"type": "input_text", "text": head(u) + (" - not judged yet: call judge_attachment for it first."
                                                      if u["status"] == "new" else "")}
    text = u["text"] or ""
    if u["kind"] in ("word", "text", "slides", "sheet") or (u["kind"] == "pdf" and text):
        size, n = part_size(), parts_of(text)
        own = " (the PDF's own text; [page N] = its page)" if u["kind"] == "pdf" else ""
        more = (f"\n[... this was part 1 of {n} (parts of {size:,} letters). read_attachment(attachment_id="
                f"{u['id']}, part=2..{n}) reads the rest; find='words' finds words in it ...]") if n > 1 else ""
        return [label, {"type": "input_text", "text": f"Text of A{u['id']}{own}:\n{text[:size]}{more}"}]
    data = base64.b64encode(file_path(u).read_bytes()).decode()
    if u["kind"] == "pdf":
        return [label, {"type": "input_file", "filename": u["name"], "file_data": "data:application/pdf;base64," + data}]
    mime = IMAGE_TYPES.get(Path(u["path"]).suffix.lower(), "image/jpeg")
    return [label, {"type": "input_image", "detail": "auto", "image_url": f"data:{mime};base64,{data}"}]


def part_size():
    return max(2000, min(config.ATTACH_INLINE_CHARS, 60000))   # a tool answer holds at most ~70,000 letters


def parts_of(text):
    return max(1, -(-len(text or "") // part_size()))


def read_more(u, part=None, find=None):
    """read_attachment: one part of a long attached file, or where some words are in it."""
    text, size = u.get("text") or "", part_size()
    if not text:
        return {"error": "This file has no text to read in parts (a picture or a scanned PDF): it was sent as it is."}
    n = parts_of(text)
    if find:
        words = [w for w in re.findall(r"\w+", str(find).lower()) if len(w) > 1]
        found = []
        for i in range(n):
            piece = text[i * size:(i + 1) * size]
            low = piece.lower()
            if words and all(w in low for w in words):
                at = low.find(words[0])
                found.append({"part": i + 1, "text": piece[max(0, at - 300):at + 700]})
        return {"attachment": f"A{u['id']}", "parts": n, "found": found[:12],
                **({} if found else {"note": "Not found. Try other words or the other language."})}
    try:
        p = int(part or 1)
    except (TypeError, ValueError):
        p = 1
    if not 1 <= p <= n:
        return {"error": f"A{u['id']} has parts 1-{n}."}
    return {"attachment": f"A{u['id']}", "part": p, "parts": n, "text": text[(p - 1) * size:p * size]}


def note(u, why):
    """A file that is not sent again: one line instead of the file."""
    return {"type": "input_text", "text": head(u) + " " + why}
