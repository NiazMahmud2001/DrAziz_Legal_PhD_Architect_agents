"""Papers Dr. Aziz uploads in this app (Library -> Upload a legal file).

They are kept in the legal archive of the email assistant (Dr Codel), on its Render disk, next to his legal emails.
The email assistant reads each one in the background: the text inside a PDF / Word / Excel file by code, every
scanned page or picture by OCR (a page it already read elsewhere is not read again). Identity documents are refused.

Here they behave like the papers of legal.db: the same Library, search, [D<id>.<part>] references and page viewer.
Their ids start above 100000, so they never mix with legal.db's.
"""
import threading
import time
from pathlib import Path

import config
import emails
import store

BASE = 100000
API = "/api/v1/legal/archive/documents"
_LIST = {"at": 0.0, "value": [], "lock": threading.Lock()}


class PaperError(RuntimeError):
    pass


def is_remote(file_id):
    try:
        return int(file_id) > BASE
    except (TypeError, ValueError):
        return False


def _call(path, **kw):
    try:
        return emails._get(path, **kw)
    except emails.EmailError as err:
        raise PaperError(str(err)) from err


# --- adding and removing ---------------------------------------------------------------------------------------
def upload(name, data, folder=""):
    """Sends one file (bytes, or a Path: streamed, any size) to the email assistant, which keeps it and starts reading
    it. Returns its info."""
    if isinstance(data, Path):
        path = data

        def data():
            with open(path, "rb") as fh:
                while block := fh.read(1 << 20):
                    yield block

        size = path.stat().st_size
    else:
        size = len(data)
    timeout = max(300, int(size / 1048576 * 3))  # big files: a few seconds per MB
    info = _call(API, params={"name": name, "folder": folder or ""}, method="POST", content=data, timeout=timeout).json()
    _forget()
    return info


def keep(file_id):
    """He keeps a paper the AI thought was not legal."""
    info = _call(f"{API}/{int(file_id)}/keep", method="POST").json()
    _forget()
    return info


def set_aside(d):
    """True for a paper the AI thought was not legal and he has not kept (the AI does not use it)."""
    return d.get("legal") is False and not d.get("kept")


def delete(file_id):
    info = _call(f"{API}/{int(file_id)}", method="DELETE").json()
    _forget()
    with store.db() as con:
        con.execute("DELETE FROM paper_refs WHERE doc_id=?", (int(file_id),))
    return info


def _forget():
    with _LIST["lock"]:
        _LIST["at"] = 0.0


# --- what is there -----------------------------------------------------------------------------------------------
def documents(fresh=False):
    """The uploaded papers with how far their reading is (asked at most every 20 seconds). [] when not linked."""
    if not config.EMAIL_ON:
        return []
    with _LIST["lock"]:
        if not fresh and time.time() - _LIST["at"] < 20:
            return _LIST["value"]
    try:
        value = _call(API, timeout=60).json().get("documents") or []
    except PaperError:
        value = []
    with _LIST["lock"]:
        _LIST.update(at=time.time(), value=value)
    return value


def folders():
    groups = {}
    for d in documents():
        g = groups.setdefault(d["folder"], {"folder": d["folder"], "files": 0, "parts": 0})
        g["files"] += 1
        g["parts"] += d.get("read") or 0
    return sorted(groups.values(), key=lambda g: g["folder"])


def files_in(folder):
    """The papers of one folder, as the Library page lists files."""
    out = []
    for d in documents():
        if d["folder"] == folder:
            reading = d["status"] == "reading"
            out.append({"id": d["id"], "name": d["name"], "ext": d["ext"], "parts": d["parts"],
                        "languages": d["languages"] + (" · being read now" if reading else "")
                        + (" · ⚠️ not a legal paper? (set aside)" if set_aside(d) else ""),
                        "status": "done" if d["parts"] else ("reading" if reading else "skipped"),
                        "note": d["error"] or d["note"]})
    return out


def list_files(folder):
    like = (folder or "").lower()
    return [{"file_id": d["id"], "file": d["path"], "parts": d["parts"], "languages": d["languages"],
             **({"note": "being read now - some pages may not be ready yet"} if d["status"] == "reading" else {})}
            for d in documents() if like in d["path"].lower() and not set_aside(d)]


def _remember(doc_id, path, name, no, label):
    with store.db() as con:
        con.execute("INSERT INTO paper_refs(doc_id, no, name, file, label) VALUES(?, ?, ?, ?, ?) ON CONFLICT(doc_id, no) "
                    "DO UPDATE SET name=excluded.name, file=excluded.file, label=excluded.label",
                    (doc_id, no, name, path, label))


def search(query, folder=None, limit=8):
    """Pages of the uploaded papers about `query`, as library.search gives them."""
    if not config.EMAIL_ON or not (query or "").strip():
        return []
    try:
        hits = _call(API, params={"q": query[:500], "folder": folder or "", "limit": limit}, timeout=60).json()["hits"]
    except (PaperError, KeyError, ValueError):
        return []
    out = []
    for h in hits:
        _remember(h["doc_id"], h["path"], h["name"], h["no"], h["label"])
        hit = {"ref": f"D{h['doc_id']}.{h['no']}", "file_id": h["doc_id"], "part": h["no"], "file": h["path"],
               "label": h["label"], "language": h["language"], "english": h["english"], "found_by": "words"}
        if h.get("original"):
            hit["original"] = h["original"]
        out.append(hit)
    return out


def _doc(file_id, parts="", max_chars=60000):
    try:
        return _call(f"{API}/{int(file_id)}", params={"parts": parts, "max_chars": max_chars}).json()
    except PaperError as err:
        if "not found" in str(err).lower():
            return None
        raise


def read(file_id, parts=None, max_chars=50000):
    """As library.read: the pages of one uploaded paper for the AI."""
    wanted = ",".join(str(int(p)) for p in parts or [] if str(p).lstrip("-").isdigit())
    try:
        d = _doc(file_id, wanted, max_chars)
    except PaperError as err:
        return {"error": f"The uploaded paper D{file_id} could not be read now: {err}"}
    if d is None:
        return {"error": f"There is no file D{file_id}."}
    info = {"file_id": d["id"], "file": d["path"], "languages": d["languages"], "parts_total": d["parts"]}
    if d["status"] == "reading":
        info["note"] = "This paper is still being read: some pages are not ready yet."
    out, left = [], []
    for it in d["items"]:
        ref = f"D{d['id']}.{it['no']}"
        if "too long" in it.get("note", ""):
            left.append(it["no"])
            continue
        if it["status"] != "done" or "text" not in it:
            out.append({"ref": ref, "label": it["label"], "note": it.get("note", "")})
            continue
        _remember(d["id"], d["path"], d["name"], it["no"], it["label"])
        page = {"ref": ref, "label": it["label"], "language": it.get("language", "")}
        if it["text"] == it["english"]:
            page["text"] = it["text"]
        else:
            page.update(english=it["english"], original=it["text"])
        out.append(page)
    info["parts"] = out
    if left:
        info["not_included"] = f"{len(left)} more parts did not fit; ask for them by number: " + ", ".join(map(str, left[:80]))
    return info


def part(file_id, no):
    """As library.part: one page for the viewer."""
    try:
        d = _doc(file_id, str(int(no)))
    except PaperError:
        return None
    if d is None or not d["items"] or d["items"][0]["status"] == "skipped":
        return None
    it = d["items"][0]
    _remember(d["id"], d["path"], d["name"], it["no"], it["label"])
    words = (it["label"] or "").split()
    return {"ref": f"D{d['id']}.{no}", "file_id": d["id"], "no": no, "file": d["path"], "name": d["name"],
            "ext": d["ext"], "label": it["label"], "method": it["method"], "language": it.get("language", ""),
            "status": it["status"] if it["status"] == "done" else "todo", "text": it.get("text") or it.get("note", ""),
            "english": it.get("english") or "", "index": no, "total": d["parts"], "prev": no - 1 if no > 1 else None,
            "next": no + 1 if no < d["parts"] else None, "original": True,
            "page": int(words[1]) if len(words) == 2 and words[0] == "page" and words[1].isdigit() else None}


def ref_label(file_id, no):
    with store.db() as con:
        r = con.execute("SELECT name, file, label FROM paper_refs WHERE doc_id=? AND no=?", (int(file_id), int(no))).fetchone()
    if r:
        return {"name": r["name"], "file": r["file"], "label": r["label"]}
    p = part(file_id, no)
    return {"name": p["name"], "file": p["file"], "label": p["label"]} if p else None


def file(file_id):
    """(name, open response) of the uploaded file itself."""
    for d in documents(fresh=True):
        if d["id"] == int(file_id):
            return d["name"], _call(f"{API}/{int(file_id)}/file", stream=True)
    return None
