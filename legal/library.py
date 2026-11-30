"""The legal papers: data/legal.db, made by other Code/legal_ingest.py (text + English for every page),
plus the papers uploaded in this app (newpapers.py: kept and read in the email assistant, ids above 100000).

This app only reads legal.db. A newer copy can replace it at any time (python app.py copy-db, or
Settings -> Upload in the app). Chats and emails are in app.db and stay.
"""
import gzip
import hashlib
import os
import shutil
import sqlite3
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import config
import newpapers
import store

READ_STATUSES = ("done", "check")


class NoLibrary(RuntimeError):
    pass


def _uri(path, mode="ro"):
    return "file:" + quote(Path(path).resolve().as_posix(), safe="/:") + f"?mode={mode}"


@contextmanager
def connect(path=None):
    path = Path(path or config.LEGAL_DB)
    if not path.is_file():
        raise NoLibrary("There is no legal database yet. Copy it with: python app.py copy-db "
                        "(or upload legal.db in Settings).")
    con = sqlite3.connect(_uri(path), uri=True, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.create_function("norm", 1, store.norm, deterministic=True)
    try:
        yield con
    finally:
        con.close()


def available():
    return config.LEGAL_DB.is_file()


# --- copying / replacing legal.db --------------------------------------------------------------------
def check_db(path):
    """Is this a legal.db from legal_ingest.py? Returns its counts, or raises ValueError with the reason."""
    path = Path(path)
    with open(path, "rb") as fh:
        if fh.read(16) != b"SQLite format 3\x00":
            raise ValueError("This is not an SQLite database file.")
    try:
        with connect(path) as con:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
            missing = {"files", "parts", "search"} - names
            if missing:
                raise ValueError("This database has no " + ", ".join(sorted(missing)) +
                                 " table. Is it the legal.db from legal_ingest.py?")
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("The database file is damaged (quick_check failed).")
            files = con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            parts = con.execute(f"SELECT COUNT(*) FROM parts WHERE status IN {READ_STATUSES}").fetchone()[0]
            todo = con.execute("SELECT COUNT(*) FROM parts WHERE status IN ('todo', 'error')").fetchone()[0]
    except sqlite3.DatabaseError as err:
        raise ValueError(f"The database could not be read: {err}") from err
    return {"files": files, "parts": parts, "waiting": todo}


def copy_db(src, dst=None):
    """Copies a legal.db safely (also while legal_ingest.py has it open) and puts it in place of the old one.
    The source is only read. Returns the counts of the new copy."""
    src, dst = Path(src), Path(dst or config.LEGAL_DB)
    if not src.is_file():
        raise ValueError(f"Not found: {src}")
    with open(src, "rb") as fh:
        packed = fh.read(2) == b"\x1f\x8b"
    if packed:                                    # legal.db.gz: unpack it next to the target first
        dst.parent.mkdir(parents=True, exist_ok=True)
        plain = dst.with_name(dst.name + ".unpacked")
        with gzip.open(src, "rb") as fin, open(plain, "wb") as fout:
            shutil.copyfileobj(fin, fout, 1 << 20)
        try:
            return copy_db(plain, dst)
        finally:
            plain.unlink(missing_ok=True)
    if src.resolve() == dst.resolve():
        raise ValueError("The source and the target are the same file.")
    check_db(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".new")
    tmp.unlink(missing_ok=True)
    source = sqlite3.connect(_uri(src), uri=True)
    target = sqlite3.connect(tmp)
    try:
        source.backup(target)
        target.execute("PRAGMA journal_mode=DELETE")  # one plain file, no -wal / -shm next to it
        target.commit()
    finally:
        target.close()
        source.close()
    counts = check_db(tmp)
    for attempt in range(10):  # Windows: the old file may be open for a moment by a search
        try:
            os.replace(tmp, dst)
            break
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.3)
    for extra in (dst.with_name(dst.name + "-wal"), dst.with_name(dst.name + "-shm")):
        extra.unlink(missing_ok=True)
    _CACHE.clear()
    return counts


def ensure_present():
    """On a new server (Render disk): take the copy shipped with the code, if there is one, and take it
    again when a newer one is shipped. A copy uploaded in /admin is kept until a new one is shipped."""
    if config.BUNDLED_DB.resolve() == config.LEGAL_DB.resolve() or not config.BUNDLED_DB.is_file():
        return None
    digest = hashlib.sha1(config.BUNDLED_DB.read_bytes()).hexdigest()
    if config.LEGAL_DB.is_file() and store.get_setting("bundled_sha1") == digest:
        return None
    counts = copy_db(config.BUNDLED_DB)
    store.set_setting("bundled_sha1", digest)
    store.log("database", f"took the legal.db shipped with the code ({counts['files']} files)")
    return counts


# --- what is in it -------------------------------------------------------------------------------------
_CACHE = {}


def _cached(name, build):
    """Small results that only change when legal.db is replaced."""
    try:
        stamp = config.LEGAL_DB.stat().st_mtime_ns
    except OSError:
        stamp = None
    hit = _CACHE.get(name)
    if hit and hit[0] == stamp:
        return hit[1]
    value = build()
    _CACHE[name] = (stamp, value)
    return value


def stats():
    def build():
        with connect() as con:
            r = con.execute("SELECT COUNT(*) files, SUM(status='skipped') skipped FROM files WHERE status <> 'gone'"
                            ).fetchone()
            parts = con.execute(f"SELECT COUNT(*) FROM parts WHERE status IN {READ_STATUSES}").fetchone()[0]
            waiting = con.execute("SELECT COUNT(*) FROM parts WHERE status IN ('todo', 'error')").fetchone()[0]
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(config.LEGAL_DB.stat().st_mtime))
        return {"files": r["files"], "skipped": r["skipped"] or 0, "parts": parts, "waiting": waiting, "copied": when}
    if not available():
        return {"files": 0, "parts": 0, "waiting": 0, "copied": None}
    return _cached("stats", build)


def folders():
    """Every folder with its number of files and pages (for the Library page and the AI's overview)."""
    def build():
        with connect() as con:
            rows = con.execute("SELECT folder, COUNT(*) files, COALESCE(SUM(parts), 0) parts FROM files "
                               "WHERE status NOT IN ('gone', 'skipped') GROUP BY folder ORDER BY folder").fetchall()
        return [{"folder": shown(r["folder"]), "files": r["files"], "parts": r["parts"]} for r in rows]
    return (_cached("folders", build) if available() else []) + newpapers.folders()


def overview():
    """A short map of the papers for the AI's instructions."""
    if not available() and not newpapers.folders():
        return "(No legal database is loaded yet.)"
    s = stats()
    lines = [f"{s['files']} files, {s['parts']} readable pages/parts (copied {s['copied']}). Folders (files):"]
    for f in folders():
        lines.append(f"- {f['folder']} ({f['files']})")
    return "\n".join(lines)


def shown(path):
    """Paths are stored with Windows backslashes; shown with /."""
    return (path or "").replace("\\", "/")


def _file_row(con, file_id):
    return con.execute("SELECT id, path, folder, name, ext, status, note, languages, parts FROM files WHERE id=?",
                       (file_id,)).fetchone()


def list_files(folder=None, limit=150):
    """Without a folder: the folders. With one (or part of a name): the files in it."""
    if not folder:
        return {"folders": folders()}
    if not available():
        return {"files": newpapers.list_files(folder), "more": False}
    like = "%" + folder.replace("/", "\\").strip("\\ ") + "%"
    with connect() as con:
        rows = con.execute("SELECT id, path, name, parts, languages, status FROM files WHERE status NOT IN ('gone') "
                           "AND (folder LIKE ? OR name LIKE ?) ORDER BY path LIMIT ?", (like, like, limit)).fetchall()
    return {"files": [{"file_id": r["id"], "file": shown(r["path"]), "parts": r["parts"], "languages": r["languages"],
                       **({"note": "not read (identity document or empty) - never shown"} if r["status"] == "skipped"
                          else {})} for r in rows] + newpapers.list_files(folder),
            "more": len(rows) == limit}


def files_in(folder):
    """The files of one exact folder (Library page)."""
    if folder == "Uploaded" or folder.startswith("Uploaded/"):
        return newpapers.files_in(folder)
    with connect() as con:
        rows = con.execute("SELECT id, name, ext, parts, languages, status, note FROM files "
                           "WHERE folder = ? AND status <> 'gone' ORDER BY name",
                           (folder.replace("/", "\\"),)).fetchall()
    return [dict(r) for r in rows]


# --- snippets from the real text (not the folded search copy) -------------------------------------------
_FOLD = {"ة": "ه", "ى": "ي", "ـ": ""}


def _fold_map(s):
    """s folded for finding words (no accents or Arabic marks, lower case) + where each folded letter came from."""
    out, where = [], []
    for i, ch in enumerate(s):
        for c in unicodedata.normalize("NFD", ch):
            if unicodedata.category(c) == "Mn":
                continue
            for low in _FOLD.get(c, c).lower():
                out.append(low)
                where.append(i)
    return "".join(out), where


def fold(s):
    return _fold_map(s)[0]


def snippet(text, words, width=360):
    """About `width` letters of `text` around the first place one of `words` appears (else its start)."""
    text = (text or "").strip()
    if len(text) <= width:
        return text
    folded, where = _fold_map(text)
    best = None
    for w in words:
        pos = folded.find(w)
        if pos >= 0 and (best is None or pos < best):
            best = pos
    if best is None:
        return text[:width].rsplit(" ", 1)[0] + " …"
    centre = where[best]
    start = max(0, centre - width // 3)
    end = min(len(text), start + width)
    piece = text[start:end]
    if start > 0:
        piece = "… " + piece.split(" ", 1)[-1]
    if end < len(text):
        piece = piece.rsplit(" ", 1)[0] + " …"
    return piece


# --- search -------------------------------------------------------------------------------------------
def _fts(con, words, folder_like, limit):
    """Pages that have all the words, then pages that have some of them (best first)."""
    found, seen = [], set()
    sql = ("SELECT CAST(search.file_id AS INTEGER) AS fid, CAST(search.no AS INTEGER) AS no FROM search "
           "JOIN files f ON f.id = CAST(search.file_id AS INTEGER) "
           "WHERE search MATCH ? AND f.status NOT IN ('skipped', 'gone') AND (? = '' OR f.path LIKE ?) "
           "ORDER BY bm25(search) LIMIT ?")
    for joiner in (" AND ", " OR "):
        if len(found) >= limit or (joiner == " OR " and len(words) < 2):
            break
        try:
            rows = con.execute(sql, (store.match_expr(words, joiner), folder_like, folder_like or "%", limit)).fetchall()
        except sqlite3.OperationalError:
            continue
        for r in rows:
            if (r["fid"], r["no"]) not in seen:
                seen.add((r["fid"], r["no"]))
                found.append((r["fid"], r["no"]))
    return found[:limit]


def search(query, folder=None, limit=8, meaning=True):
    """Pages about `query`, best first: keyword search (Arabic and English), mixed with meaning search
    when its vectors were built. Each hit: ref (D<file>.<part>), file, page label, short text."""
    import vectors

    limit = max(1, min(int(limit or 8), 20))
    uploaded = newpapers.search(query, folder, limit)
    if not available():
        return uploaded
    terms = store.search_words(query)
    folder_like = ("%" + folder.replace("/", "\\").strip("\\ ") + "%") if folder else ""
    with connect() as con:
        keyword = _fts(con, terms, folder_like, 30) if terms else []
        by_meaning, chunk_of = [], {}
        if meaning and vectors.ready("doc"):
            paths = {}
            try:
                close = vectors.search("doc", query, 40)
            except Exception:  # OpenAI not reachable: the keyword search still works
                close = []
            for key, chunk, _score in close:
                path, _, no = key.rpartition("#")
                if path not in paths:
                    row = con.execute("SELECT id FROM files WHERE path=? AND status NOT IN ('skipped', 'gone')",
                                      (path,)).fetchone()
                    paths[path] = row["id"] if row else None
                if paths[path] is None or (folder_like and folder_like.strip("%").lower() not in path.lower()):
                    continue
                hit = (paths[path], int(no))
                if hit not in chunk_of:
                    chunk_of[hit] = chunk
                    by_meaning.append(hit)
        score = {}
        for ranked in (keyword, by_meaning):  # reciprocal rank fusion: good in either list = near the top
            for rank, hit in enumerate(ranked):
                score[hit] = score.get(hit, 0) + 1 / (60 + rank)
        best = sorted(score, key=score.get, reverse=True)[:limit]
        words = [fold(w) for t in terms for w in [t] + store.variants(t)]
        hits = []
        for fid, no in best:
            r = con.execute("SELECT f.path, p.label, p.language, p.text, p.english FROM parts p JOIN files f "
                            "ON f.id = p.file_id WHERE p.file_id=? AND p.no=?", (fid, no)).fetchone()
            if not r:
                continue
            english = r["english"] or ""
            if (fid, no) in chunk_of and not any(w in fold(english) for w in words):
                parts = vectors.chunks(english or r["text"] or "")
                k = min(chunk_of[(fid, no)], len(parts) - 1) if parts else 0
                found_en = (parts[k][:360] + " …") if parts else ""
            else:
                found_en = snippet(english, words)
            hit = {"ref": f"D{fid}.{no}", "file_id": fid, "part": no, "file": shown(r["path"]), "label": r["label"],
                   "language": r["language"], "english": found_en}
            if (r["text"] or "") != english and r["text"]:
                hit["original"] = snippet(r["text"], words, 240)
            hit["found_by"] = " + ".join(k for k, lst in (("words", keyword), ("meaning", by_meaning)) if (fid, no) in lst)
            hits.append(hit)
    mixed = []
    for i in range(max(len(hits), len(uploaded))):  # the best of each first
        mixed += [h for h in (hits[i] if i < len(hits) else None, uploaded[i] if i < len(uploaded) else None) if h]
    return mixed[:limit]


# --- reading -------------------------------------------------------------------------------------------
def read(file_id, parts=None, max_chars=50000):
    """A file's pages for the AI: the English and the original text. parts = page/part numbers (None = from
    the start until max_chars)."""
    if newpapers.is_remote(file_id):
        return newpapers.read(file_id, parts, max_chars)
    with connect() as con:
        f = _file_row(con, file_id)
        if not f or f["status"] == "gone":
            return {"error": f"There is no file D{file_id}."}
        info = {"file_id": f["id"], "file": shown(f["path"]), "languages": f["languages"], "parts_total": f["parts"]}
        if f["status"] == "skipped":
            return dict(info, note="This file is never read or shown (identity document, password file or empty).")
        rows = con.execute("SELECT no, label, method, language, status, text, english FROM parts WHERE file_id=? "
                           "ORDER BY no", (file_id,)).fetchall()
    wanted = set(int(p) for p in parts or [] if str(p).lstrip("-").isdigit())
    out, used, left_out, full = [], 0, [], False
    for r in rows:
        if wanted and r["no"] not in wanted:
            continue
        if r["status"] not in READ_STATUSES:
            if wanted or r["status"] in ("todo", "error"):
                out.append({"ref": f"D{file_id}.{r['no']}", "label": r["label"],
                            "note": {"blank": "blank page", "skipped": "not shown (identity document)"}.get(
                                r["status"], "not read yet")})
            continue
        english, text = r["english"] or "", r["text"] or ""
        size = len(english) + (len(text) if text != english else 0)
        if full or (out and used + size > max_chars):  # pages stay in order: the rest is asked for next time
            full = True
            left_out.append(r["no"])
            continue
        used += size
        page = {"ref": f"D{file_id}.{r['no']}", "label": r["label"], "language": r["language"]}
        if r["status"] == "check":
            page["warning"] = "the reading of this page may be incomplete - check the original"
        if text == english:
            page["text"] = text
        else:
            page["english"] = english
            page["original"] = text
        out.append(page)
    info["parts"] = out
    if left_out:
        info["not_included"] = (f"{len(left_out)} more parts did not fit; ask for them by number: "
                                + ", ".join(map(str, left_out[:80])))
    if wanted and not out:
        info["note"] = "None of those part numbers exist in this file."
    return info


def part(file_id, no):
    """One page for the viewer: the original text, the English, and the neighbours."""
    if newpapers.is_remote(file_id):
        return newpapers.part(file_id, no)
    with connect() as con:
        f = _file_row(con, file_id)
        if not f or f["status"] in ("gone", "skipped"):
            return None
        r = con.execute("SELECT no, label, method, language, status, text, english FROM parts WHERE file_id=? AND no=?",
                        (file_id, no)).fetchone()
        if not r or r["status"] == "skipped":
            return None
        nos = [x[0] for x in con.execute("SELECT no FROM parts WHERE file_id=? ORDER BY no", (file_id,))]
    i = nos.index(no)
    return {"ref": f"D{file_id}.{no}", "file_id": file_id, "no": no, "file": shown(f["path"]), "name": f["name"],
            "ext": f["ext"], "label": r["label"], "method": r["method"], "language": r["language"],
            "status": r["status"], "text": r["text"] or "", "english": r["english"] or "",
            "index": i + 1, "total": len(nos), "prev": nos[i - 1] if i else None,
            "next": nos[i + 1] if i + 1 < len(nos) else None, "original": original_path(file_id) is not None,
            "page": _page_number(r["label"])}


def _page_number(label):
    words = (label or "").split()
    return int(words[1]) if len(words) == 2 and words[0] == "page" and words[1].isdigit() else None


def ref_label(file_id, no):
    """'name.pdf, page 3' for a citation, or None if it does not exist."""
    if newpapers.is_remote(file_id):
        return newpapers.ref_label(file_id, no)
    try:
        with connect() as con:
            r = con.execute("SELECT f.name, f.path, p.label FROM parts p JOIN files f ON f.id = p.file_id "
                            "WHERE p.file_id=? AND p.no=? AND f.status NOT IN ('skipped', 'gone')",
                            (file_id, no)).fetchone()
    except NoLibrary:
        return None
    return {"name": r["name"], "file": shown(r["path"]), "label": r["label"]} if r else None


def original_path(file_id):
    """The original file on this computer, if it is there (never for skipped files)."""
    root = config.LEGAL_FILES_DIR
    if newpapers.is_remote(file_id) or not str(root) or not root.is_dir():
        return None
    with connect() as con:
        r = con.execute("SELECT path, status FROM files WHERE id=?", (file_id,)).fetchone()
    if not r or r["status"] in ("skipped", "gone"):
        return None
    base = root.resolve()
    path = (base / shown(r["path"])).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        return None
    return path


def all_parts():
    """(path, no, label, english or text) of every readable part (for building the meaning search)."""
    with connect() as con:
        for r in con.execute("SELECT f.path, p.no, p.label, COALESCE(NULLIF(p.english, ''), p.text) AS body "
                             "FROM parts p JOIN files f ON f.id = p.file_id "
                             f"WHERE p.status IN {READ_STATUSES} AND f.status NOT IN ('skipped', 'gone') "
                             "ORDER BY f.path, p.no"):
            if (r["body"] or "").strip():
                yield r["path"], r["no"], r["label"], r["body"]
