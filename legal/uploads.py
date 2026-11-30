"""Files attached to a question: PDF, Word (.docx), pictures and plain text.

They are kept in DATA_DIR/uploads (never on GitHub) and sent to the AI with the question. The AI first
judges each file: a document for this legal work is used (and can be cited as [A<n>]); anything else is
set aside and not sent again. Identity documents are refused by their name, as in legal_ingest.py.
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
         ".gif": "image", ".txt": "text", ".md": "text", ".csv": "text", ".eml": "text"}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}
KIND_NAMES = {"pdf": "PDF", "word": "Word document", "image": "picture", "text": "text file"}
NEVER = re.compile(r"هوية|هويه|جواز|تأشيرة|تاشيرة|اقامة|إقامة|رخصة.?قيادة|كلمة.?(السر|المرور)|passport|emirates.?id|"
                   r"\bid.?card|identity.?card|\bvisa\b|residence.?permit|driving.?licen[cs]e|password|passwd", re.I)
MAX_FILES = 8                      # files with one question
MAX_TEXT = 150_000                 # letters of a Word / text file sent to the AI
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
            ".webp": data[:4] == b"RIFF" and data[8:12] == b"WEBP", ".docx": data[:2] == b"PK"}.get(ext, True)


# --- saving ----------------------------------------------------------------------------------------------
def save(name, data):
    """Checks and keeps one uploaded file (not yet tied to a chat). Returns its info for the page."""
    name = Path(str(name or "").replace("\\", "/")).name.strip()[:200] or "file"
    ext = Path(name).suffix.lower()
    if NEVER.search(name):
        raise UploadError("Identity documents and password files are never sent to the AI (by their name).")
    if ext not in KINDS:
        raise UploadError(f"{ext or 'This file type'} cannot be read. Attach a PDF, a Word file (.docx), "
                          "a picture (JPG, PNG, WEBP) or a text file.")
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
    if kind in ("word", "text") and not text.strip():
        raise UploadError("There is no text in this file.")
    with store.db() as con:
        cur = con.execute("INSERT INTO uploads(name, kind, size, text, status, created) VALUES(?, ?, ?, ?, 'new', ?)",
                          (name, kind, len(data), text[:MAX_TEXT * 2], store.now()))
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
    if u["kind"] in ("word", "text"):
        text = u["text"] or ""
        cut = " [... the rest was cut: it is too long ...]" if len(text) > MAX_TEXT else ""
        return [label, {"type": "input_text", "text": f"Text of A{u['id']}:\n{text[:MAX_TEXT]}{cut}"}]
    data = base64.b64encode(file_path(u).read_bytes()).decode()
    if u["kind"] == "pdf":
        return [label, {"type": "input_file", "filename": u["name"], "file_data": "data:application/pdf;base64," + data}]
    mime = IMAGE_TYPES.get(Path(u["path"]).suffix.lower(), "image/jpeg")
    return [label, {"type": "input_image", "detail": "auto", "image_url": f"data:{mime};base64,{data}"}]


def note(u, why):
    """A file that is not sent again: one line instead of the file."""
    return {"type": "input_text", "text": head(u) + " " + why}
