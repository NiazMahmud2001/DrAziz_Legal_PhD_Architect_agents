r"""His papers and his writing, from six databases of the same shape (tables files, parts, search):

  data/phd_files.db  his PhD files                 ids 1 - 99,999         (Other Code/phd_ingest.py on the PC)
  data/books.db      the books he scanned          ids 200,001 - 299,999
  data/newspaper.db  his newspaper articles        ids 300,001 - 399,999
  data/x_posts.db    his X posts                   ids 400,001 - 1,399,999
  data/instagram.db  his Instagram captions        ids 1,400,001 - 2,399,999
  data/papers.db     papers uploaded in this app   ids 100,001 - 199,999  (papers.py)

The five from the PC are only read here; /admin replaces one or merges a new part into it (merge_new). Because every
source has its own id range, a reference [D12.3] always points at one file, whichever database it is in.
Paths are "<collection>\<path in its folder>", e.g. "PhD files\proposal.docx" or "X posts\2026-11\<id>".
"""
import gzip
import hashlib
import os
import shutil
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import config
import store

READ_STATUSES = ("done", "check")
UPLOAD_BASE = 100000            # papers uploaded in this app: ids 100001 - 199999 (papers.db)
UPLOAD_LAST = 199999
HIDDEN = ("skipped", "gone", "aside")  # never in search; 'aside' = an upload the AI thought unrelated (until kept)
SOURCES = config.SOURCES        # key -> label, first / last file id, db path (one database per source)


class NoLibrary(RuntimeError):
    pass


def _uri(path, mode="ro"):
    return "file:" + quote(Path(path).resolve().as_posix(), safe="/:") + f"?mode={mode}"


def source_of(file_id):
    """Which database a file id belongs to: a key of SOURCES, or 'uploads'."""
    i = int(file_id)
    if UPLOAD_BASE < i <= UPLOAD_LAST:
        return "uploads"
    for key, s in SOURCES.items():
        if s["first"] <= i <= s["last"]:
            return key
    return "phd_files"


def db_for(file_id):
    key = source_of(file_id)
    return config.PAPERS_DB if key == "uploads" else SOURCES[key]["db"]


def in_library(sha256):
    """Where the same file already is in the PhD files / books (or "")."""
    for key in ("phd_files", "books"):
        path = SOURCES[key]["db"]
        if not path.is_file():
            continue
        with connect(path) as con:
            try:
                r = con.execute("SELECT path FROM files WHERE sha256=? AND status NOT IN ('gone', 'skipped')",
                                (sha256,)).fetchone()
            except sqlite3.OperationalError:  # made before files had a sha256
                r = None
        if r:
            return shown(r["path"])
    return ""


@contextmanager
def connect(path=None):
    path = Path(path or config.PHD_DB)
    if not path.is_file():
        raise NoLibrary("There is no PhD database yet. Upload one in /admin (PhD databases), or on this PC: "
                        "python app.py copy-db.")
    con = sqlite3.connect(_uri(path), uri=True, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.create_function("norm", 1, store.norm, deterministic=True)
    try:
        yield con
    finally:
        con.close()


def _dbs():
    """The databases that exist now: (path, is the uploads one), the five sources first."""
    out = [(s["db"], False) for s in SOURCES.values() if s["db"].is_file()]
    return out + ([(config.PAPERS_DB, True)] if config.PAPERS_DB.is_file() else [])


def available():
    return bool(_dbs())


# --- the databases: check, replace, merge a new part, download ------------------------------------------
def migrate_old():
    """Once, on a server that still has the old single phd.db: it becomes phd_files.db (only its PhD files rows)."""
    old = config.OLD_PHD_DB
    new = SOURCES["phd_files"]["db"]
    if not old.is_file() or new.exists():
        return False
    os.replace(old, new)
    for extra in ("-wal", "-shm"):
        Path(str(old) + extra).unlink(missing_ok=True)
    con = sqlite3.connect(new)
    try:
        ids = [r[0] for r in con.execute("SELECT id FROM files WHERE id > ?", (SOURCES["phd_files"]["last"],))]
        for i in ids:  # copies of uploaded papers from the old round trip: papers.db has them
            con.execute("DELETE FROM search WHERE CAST(file_id AS INTEGER)=?", (i,))
            con.execute("DELETE FROM parts WHERE file_id=?", (i,))
            con.execute("DELETE FROM files WHERE id=?", (i,))
        con.commit()
    finally:
        con.close()
    _CACHE.clear()
    store.log("database", f"the old phd.db is now phd_files.db ({len(ids)} copies of uploads left out)")
    return True


def check_db(path, key=None):
    """Is this a database from phd_ingest.py (for source `key`)? Returns its counts, or raises ValueError."""
    path = Path(path)
    with open(path, "rb") as fh:
        if fh.read(16) != b"SQLite format 3\x00":
            raise ValueError("This is not an SQLite database file (a .db, or the .db.gz from phd_ingest.py pack).")
    try:
        with connect(path) as con:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
            missing = {"files", "parts"} - names
            if missing:
                raise ValueError("This database has no " + ", ".join(sorted(missing)) +
                                 " table. Is it from phd_ingest.py?")
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("The database file is damaged (quick_check failed).")
            meta = {}
            if "meta" in names:
                meta = {r[0]: r[1] for r in con.execute("SELECT key, value FROM meta")}
            files = con.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            parts = con.execute(f"SELECT COUNT(*) FROM parts WHERE status IN {READ_STATUSES}").fetchone()[0]
            todo = con.execute("SELECT COUNT(*) FROM parts WHERE status IN ('todo', 'error')").fetchone()[0]
            lo, hi = con.execute("SELECT MIN(id), MAX(id) FROM files").fetchone()
            removed = con.execute("SELECT COUNT(*) FROM removed").fetchone()[0] if "removed" in names else 0
    except sqlite3.DatabaseError as err:
        raise ValueError(f"The database could not be read: {err}") from err
    if key:
        s = SOURCES[key]
        if meta.get("source") and meta["source"] != key:
            label = SOURCES.get(meta["source"], {}).get("label", meta["source"])
            raise ValueError(f"This file is for “{label}”, not for “{s['label']}”. Upload it in its own row.")
        if files and (lo < s["first"] or hi > s["last"]):
            raise ValueError(f"Its file ids ({lo}-{hi}) are not those of “{s['label']}” ({s['first']}-{s['last']}).")
    return {"files": files, "parts": parts, "waiting": todo, "removed": removed, "kind": meta.get("kind", ""),
            "made": meta.get("made", "")}


def _unpacked(src, folder):
    """The plain .db of an upload (a .gz is unpacked next to it first). Returns (path, temporary or None)."""
    src = Path(src)
    with open(src, "rb") as fh:
        if fh.read(2) != b"\x1f\x8b":
            return src, None
    tmp = Path(folder) / f"unpacked_{os.getpid()}_{time.time_ns()}.db"
    with gzip.open(src, "rb") as fin, open(tmp, "wb") as fout:
        shutil.copyfileobj(fin, fout, 1 << 20)
    return tmp, tmp


def copy_db(src, dst=None, key=None):
    """Replaces a whole database (dst, default phd_files.db) with a checked copy of src (.db or .db.gz).
    The source is only read. The papers uploaded in the app (papers.db) are not touched."""
    key = key or "phd_files"
    src, dst = Path(src), Path(dst or SOURCES[key]["db"])
    if not src.is_file():
        raise ValueError(f"Not found: {src}")
    if src.resolve() == dst.resolve():
        raise ValueError("The source and the target are the same file.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    plain, tmp_unpacked = _unpacked(src, dst.parent)
    try:
        check_db(plain, key)
        tmp = dst.with_name(dst.name + ".new")
        tmp.unlink(missing_ok=True)
        source = sqlite3.connect(_uri(plain), uri=True)
        target = sqlite3.connect(tmp)
        try:
            source.backup(target)
            target.execute("DROP TABLE IF EXISTS removed")
            target.execute("PRAGMA journal_mode=DELETE")  # one plain file, no -wal / -shm next to it
            target.commit()
        finally:
            target.close()
            source.close()
        _ensure_search(tmp)
        counts = check_db(tmp, key)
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
    finally:
        if tmp_unpacked is not None:
            tmp_unpacked.unlink(missing_ok=True)
    _CACHE.clear()
    return counts


def _ensure_search(path):
    """Builds the keyword-search table of a database when it has none."""
    con = sqlite3.connect(path)
    try:
        con.create_function("norm", 1, store.norm, deterministic=True)
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='search'").fetchone():
            con.execute("CREATE VIRTUAL TABLE search USING fts5(file_id UNINDEXED, no UNINDEXED, text, english)")
            con.execute("INSERT INTO search SELECT file_id, no, norm(text), norm(english) FROM parts WHERE status IN "
                        "('done','check') AND (COALESCE(text,'') <> '' OR COALESCE(english,'') <> '')")
            con.commit()
    finally:
        con.close()


_MERGE_LOCK = threading.Lock()


def merge_new(key, src):
    """Adds a NEW PART (phd_ingest.py pack: only what the server did not have) to the database of `key`:
    new files are added, changed ones replaced, removed ones taken off - all in one go (all or nothing)."""
    s = SOURCES[key]
    dst = s["db"]
    dst.parent.mkdir(parents=True, exist_ok=True)
    plain, tmp_unpacked = _unpacked(src, dst.parent)
    try:
        info = check_db(plain, key)
        if info["kind"] == "full":
            raise ValueError("This is a whole database (pack --full): use “Replace whole” for it.")
        with _MERGE_LOCK:
            delta = sqlite3.connect(_uri(plain), uri=True)
            delta.row_factory = sqlite3.Row
            con = sqlite3.connect(dst, timeout=60, isolation_level=None)  # transactions by hand
            con.row_factory = sqlite3.Row
            con.create_function("norm", 1, store.norm, deterministic=True)
            try:
                if not con.execute("SELECT 1 FROM sqlite_master WHERE name='files'").fetchone():
                    for (sql,) in delta.execute("SELECT sql FROM sqlite_master WHERE type='table' AND "
                                                "name IN ('files','parts')"):
                        con.execute(sql)
                    con.execute("CREATE INDEX IF NOT EXISTS parts_hash ON parts(hash)")
                    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(file_id UNINDEXED, "
                                "no UNINDEXED, text, english)")
                    con.commit()
                con.execute("PRAGMA journal_mode=WAL")
                have_f = [r[1] for r in con.execute("PRAGMA table_info(files)")]
                for col in [r[1] for r in delta.execute("PRAGMA table_info(files)")]:
                    if col not in have_f:  # a newer phd_ingest.py added a column
                        con.execute(f"ALTER TABLE files ADD COLUMN {col}")
                        have_f.append(col)
                fcols = [c for c in (r[1] for r in delta.execute("PRAGMA table_info(files)")) if c in have_f]
                have_p = {r[1] for r in con.execute("PRAGMA table_info(parts)")}
                pcols = [c for c in (r[1] for r in delta.execute("PRAGMA table_info(parts)")) if c in have_p]
                has_removed = bool(delta.execute("SELECT 1 FROM sqlite_master WHERE name='removed'").fetchone())
                counts = {"added": 0, "replaced": 0, "removed": 0}

                def drop(fid):
                    con.execute("DELETE FROM search WHERE CAST(file_id AS INTEGER)=?", (fid,))
                    con.execute("DELETE FROM parts WHERE file_id=?", (fid,))
                    con.execute("DELETE FROM files WHERE id=?", (fid,))

                con.execute("BEGIN IMMEDIATE")
                try:
                    if has_removed:
                        for (path,) in delta.execute("SELECT path FROM removed"):
                            for (fid,) in con.execute("SELECT id FROM files WHERE path=?", (path,)).fetchall():
                                drop(fid)
                                counts["removed"] += 1
                    for f in delta.execute(f"SELECT {','.join(fcols)} FROM files").fetchall():
                        old = {r[0] for r in con.execute("SELECT id FROM files WHERE id=? OR path=?",
                                                         (f["id"], f["path"]))}
                        for fid in old:
                            drop(fid)
                        counts["replaced" if old else "added"] += 1
                        con.execute(f"INSERT INTO files({','.join(fcols)}) VALUES({','.join('?' * len(fcols))})",
                                    tuple(f))
                        con.executemany(f"INSERT INTO parts({','.join(pcols)}) VALUES({','.join('?' * len(pcols))})",
                                        [tuple(p) for p in delta.execute(f"SELECT {','.join(pcols)} FROM parts "
                                                                         "WHERE file_id=?", (f["id"],))])
                        con.execute("INSERT INTO search SELECT file_id, no, norm(text), norm(english) FROM parts "
                                    "WHERE file_id=? AND status IN ('done','check') AND "
                                    "(COALESCE(text,'') <> '' OR COALESCE(english,'') <> '')", (f["id"],))
                    con.execute("COMMIT")
                except Exception:
                    con.execute("ROLLBACK")
                    raise
                counts["files_now"] = con.execute("SELECT COUNT(*) FROM files WHERE status <> 'gone'").fetchone()[0]
            finally:
                con.close()
                delta.close()
    finally:
        if tmp_unpacked is not None:
            tmp_unpacked.unlink(missing_ok=True)
    _CACHE.clear()
    return counts


def databases():
    """Each source database for /admin: files, readable parts, waiting parts, size, last change."""
    out = []
    for key, s in SOURCES.items():
        row = {"key": key, "label": s["label"], "ids": f"{s['first']:,}-{s['last']:,}", "exists": s["db"].is_file(),
               "files": 0, "parts": 0, "waiting": 0, "bytes": 0, "changed": ""}
        if row["exists"]:
            with connect(s["db"]) as con:
                row["files"] = con.execute("SELECT COUNT(*) FROM files WHERE status NOT IN ('gone')").fetchone()[0]
                row["parts"] = con.execute(f"SELECT COUNT(*) FROM parts WHERE status IN {READ_STATUSES}").fetchone()[0]
                row["waiting"] = con.execute("SELECT COUNT(*) FROM parts WHERE status IN ('todo','error')").fetchone()[0]
            row["bytes"] = sum(Path(str(s["db"]) + x).stat().st_size for x in ("", "-wal", "-shm")
                               if Path(str(s["db"]) + x).is_file())
            row["changed"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(s["db"].stat().st_mtime))
        out.append(row)
    return out


def export_all(zip_path):
    """/admin -> Download: every database (a safe copy of each) + the uploaded papers (uploads.db), in one .zip,
    for the PC: python phd_ingest.py pull <zip>."""
    import json
    import zipfile

    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    made = {"made": time.strftime("%Y-%m-%d %H:%M:%S"), "databases": {}}
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        wanted = [(key, s["db"]) for key, s in SOURCES.items()] + [("uploads", config.PAPERS_DB)]
        for key, path in wanted:
            if not path.is_file():
                continue
            tmp = zip_path.with_name(f"{zip_path.stem}_{key}.db")
            tmp.unlink(missing_ok=True)
            source = sqlite3.connect(_uri(path), uri=True)
            target = sqlite3.connect(tmp)
            try:
                source.backup(target)
                target.execute("PRAGMA journal_mode=DELETE")
                target.commit()
                made["databases"][key] = target.execute("SELECT COUNT(*) FROM files").fetchone()[0]
            finally:
                target.close()
                source.close()
            z.write(tmp, f"{key}.db")
            tmp.unlink(missing_ok=True)
        z.writestr("manifest.json", json.dumps(made, indent=1))
    return made


def ensure_present():
    """At start: take over an old single phd.db (once)."""
    return migrate_old()


# --- what is in it -----------------------------------------------------------------------------------------
_CACHE = {}


def _stamp():
    out = []
    for p in [src["db"] for src in SOURCES.values()] + [config.PAPERS_DB]:
        try:
            out.append(p.stat().st_mtime_ns)
        except OSError:
            out.append(None)
    return tuple(out)


def _cached(name, build):
    """Small results that only change when a database changes."""
    stamp = _stamp()
    hit = _CACHE.get(name)
    if hit and hit[0] == stamp:
        return hit[1]
    value = build()
    _CACHE[name] = (stamp, value)
    return value


def forget():
    _CACHE.clear()


def stats():
    def build():
        files = skipped = parts = waiting = uploaded = 0
        for path, is_up in _dbs():
            with connect(path) as con:
                r = con.execute("SELECT COUNT(*) files, SUM(status='skipped') skipped FROM files "
                                "WHERE status NOT IN ('gone')").fetchone()
                files += r["files"]
                skipped += r["skipped"] or 0
                parts += con.execute(f"SELECT COUNT(*) FROM parts WHERE status IN {READ_STATUSES}").fetchone()[0]
                waiting += con.execute("SELECT COUNT(*) FROM parts WHERE status IN ('todo', 'error')").fetchone()[0]
                if is_up:
                    uploaded = r["files"]
        stamps = [src["db"].stat().st_mtime for src in SOURCES.values() if src["db"].is_file()]
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(max(stamps))) if stamps else None
        return {"files": files, "skipped": skipped, "parts": parts, "waiting": waiting, "copied": when,
                "uploaded": uploaded}
    if not available():
        return {"files": 0, "parts": 0, "waiting": 0, "copied": None, "uploaded": 0}
    return _cached("stats", build)


def folders():
    """Every folder with its number of files and pages (for the Library page and the AI's overview)."""
    def build():
        groups = {}
        for path, _up in _dbs():
            with connect(path) as con:
                for r in con.execute("SELECT folder, COUNT(*) files, COALESCE(SUM(parts), 0) parts FROM files "
                                     "WHERE status NOT IN ('gone', 'skipped') GROUP BY folder"):
                    g = groups.setdefault(shown(r["folder"]), {"folder": shown(r["folder"]), "files": 0, "parts": 0})
                    g["files"] += r["files"]
                    g["parts"] += r["parts"]
        return sorted(groups.values(), key=lambda g: g["folder"])
    return _cached("folders", build) if available() else []


def overview():
    """A short map of the papers for the AI's instructions."""
    if not available():
        return "(No PhD database is loaded yet.)"
    s = stats()
    lines = [f"{s['files']} files, {s['parts']} readable pages/parts. Folders (files):"]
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
    like = "%" + folder.replace("/", "\\").strip("\\ ") + "%"
    out = []
    for path, _up in _dbs():
        with connect(path) as con:
            rows = con.execute("SELECT id, path, name, parts, languages, status FROM files WHERE status NOT IN ('gone') "
                               "AND (folder LIKE ? OR name LIKE ?) ORDER BY path LIMIT ?", (like, like, limit)).fetchall()
        for r in rows:
            item = {"file_id": r["id"], "file": shown(r["path"]), "parts": r["parts"], "languages": r["languages"]}
            if r["status"] == "skipped":
                item["note"] = "not read (identity document or empty) - never shown"
            elif r["status"] == "aside":
                item["note"] = "uploaded, but it does not look related to his PhD - set aside until he keeps it"
            out.append(item)
    return {"files": out[:limit], "more": len(out) >= limit}


def files_in(folder):
    """The files of one exact folder (Library page)."""
    out = []
    for path, _up in _dbs():
        with connect(path) as con:
            out += [dict(r) for r in con.execute("SELECT id, name, ext, parts, languages, status, note FROM files "
                                                 "WHERE folder = ? AND status <> 'gone' ORDER BY name",
                                                 (folder.replace("/", "\\"),))]
    return out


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
           f"WHERE search MATCH ? AND f.status NOT IN {HIDDEN} AND (? = '' OR f.path LIKE ?) "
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


def _id_for_path(path):
    for db, _up in _dbs():
        with connect(db) as con:
            row = con.execute(f"SELECT id FROM files WHERE path=? AND status NOT IN {HIDDEN}", (path,)).fetchone()
        if row:
            return row["id"]
    return None


def search(query, folder=None, limit=8, meaning=True):
    """Pages about `query`, best first: keyword search (Arabic and English) in both databases, mixed with meaning
    search when its vectors were built. Each hit: ref (D<file>.<part>), file, page label, short text."""
    import vectors

    if not available():
        raise NoLibrary("There is no PhD database yet. Copy it with: python app.py copy-db (or upload it in /admin).")
    limit = max(1, min(int(limit or 8), 20))
    terms = store.search_words(query)
    folder_like = ("%" + folder.replace("/", "\\").strip("\\ ") + "%") if folder else ""
    keyword = []
    lists = []
    for db, _up in _dbs():
        with connect(db) as con:
            lists.append(_fts(con, terms, folder_like, 30) if terms else [])
    for i in range(max([len(x) for x in lists] or [0])):  # the best of each database first
        keyword += [lst[i] for lst in lists if i < len(lst)]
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
                paths[path] = _id_for_path(path)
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
        with connect(db_for(fid)) as con:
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
    return hits


# --- reading -------------------------------------------------------------------------------------------
def read(file_id, parts=None, max_chars=50000):
    """A file's pages for the AI: the English and the original text. parts = page/part numbers (None = from
    the start until max_chars)."""
    db = db_for(file_id)
    if not db.is_file():
        return {"error": f"There is no file D{file_id}."}
    with connect(db) as con:
        f = _file_row(con, file_id)
        if not f or f["status"] == "gone":
            return {"error": f"There is no file D{file_id}."}
        info = {"file_id": f["id"], "file": shown(f["path"]), "languages": f["languages"], "parts_total": f["parts"]}
        if f["status"] == "skipped":
            return dict(info, note="This file is never read or shown (identity document, password file or empty).")
        if f["status"] == "aside":
            info["warning"] = "Uploaded, but it does not look related to his PhD (he has not kept it): use with care."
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
        if text == english or not english:
            page["text"] = text or english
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
    db = db_for(file_id)
    if not db.is_file():
        return None
    with connect(db) as con:
        f = _file_row(con, file_id)
        if not f or f["status"] in ("gone", "skipped"):
            return None
        r = con.execute("SELECT no, label, method, language, status, text, english FROM parts WHERE file_id=? AND no=?",
                        (file_id, no)).fetchone()
        if not r or r["status"] == "skipped":
            return None
        nos = [x[0] for x in con.execute("SELECT no FROM parts WHERE file_id=? ORDER BY no", (file_id,))]
        try:  # articles and posts: where it was published
            url = (con.execute("SELECT url FROM files WHERE id=?", (file_id,)).fetchone() or [""])[0] or ""
        except sqlite3.OperationalError:
            url = ""
    i = nos.index(no)
    return {"ref": f"D{file_id}.{no}", "file_id": file_id, "no": no, "file": shown(f["path"]), "name": f["name"],
            "ext": f["ext"], "label": r["label"], "method": r["method"], "language": r["language"],
            "status": r["status"], "text": r["text"] or "", "english": r["english"] or r["text"] or "",
            "index": i + 1, "total": len(nos), "prev": nos[i - 1] if i else None,
            "next": nos[i + 1] if i + 1 < len(nos) else None, "original": original_path(file_id) is not None,
            "url": url if url.startswith(("https://", "http://")) else "",
            "page": _page_number(r["label"])}


def _page_number(label):
    words = (label or "").split()
    return int(words[1]) if len(words) in (2, 4) and words[0] == "page" and words[1].isdigit() else None


def ref_label(file_id, no):
    """'name.pdf, page 3' for a citation, or None if it does not exist."""
    db = db_for(file_id)
    if not db.is_file():
        return None
    try:
        with connect(db) as con:
            r = con.execute("SELECT f.name, f.path, p.label FROM parts p JOIN files f ON f.id = p.file_id "
                            "WHERE p.file_id=? AND p.no=? AND f.status NOT IN ('skipped', 'gone')",
                            (file_id, no)).fetchone()
    except NoLibrary:
        return None
    return {"name": r["name"], "file": shown(r["path"]), "label": r["label"]} if r else None


def original_path(file_id):
    """The original file, if it is here (never for skipped files): an uploaded paper on this server's disk, or a
    PhD file / book on this PC."""
    db = db_for(file_id)
    if not db.is_file():
        return None
    with connect(db) as con:
        r = con.execute("SELECT path, status FROM files WHERE id=?", (file_id,)).fetchone()
        stored = None
        if r and source_of(file_id) == "uploads":
            m = con.execute("SELECT stored FROM uploads_meta WHERE file_id=?", (file_id,)).fetchone()
            stored = m["stored"] if m else None
    if not r or r["status"] in ("skipped", "gone"):
        return None
    if stored:
        path = config.PAPER_FILES / stored
        return path if path.is_file() else None
    collection, _, inside = r["path"].partition("\\")
    root = config.ORIGINALS.get(collection)
    if not root or not root.is_dir():
        return None
    base = root.resolve()
    path = (base / shown(inside)).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        return None
    return path


def all_parts():
    """(path, no, label, english or text) of every readable part (for building the meaning search)."""
    for db, _up in _dbs():
        with connect(db) as con:
            rows = con.execute("SELECT f.path, p.no, p.label, COALESCE(NULLIF(p.english, ''), p.text) AS body "
                               "FROM parts p JOIN files f ON f.id = p.file_id "
                               f"WHERE p.status IN {READ_STATUSES} AND f.status NOT IN {HIDDEN} "
                               "ORDER BY f.path, p.no").fetchall()
        for r in rows:
            if (r["body"] or "").strip():
                yield r["path"], r["no"], r["label"], r["body"]


def all_parts_refs():
    """(file_id, no, path, label, body, source key) of every readable part, for the map of themes."""
    for db, is_up in _dbs():
        with connect(db) as con:
            rows = con.execute("SELECT f.id AS fid, f.path, p.no, p.label, COALESCE(NULLIF(p.english, ''), p.text) AS body "
                               "FROM parts p JOIN files f ON f.id = p.file_id "
                               f"WHERE p.status IN {READ_STATUSES} AND f.status NOT IN {HIDDEN} "
                               "ORDER BY f.path, p.no").fetchall()
        for r in rows:
            if (r["body"] or "").strip():
                yield r["fid"], r["no"], r["path"], r["label"], r["body"], ("uploads" if is_up else source_of(r["fid"]))


def original_texts(keys, limit=80, max_chars=4000):
    """His own writing in its original language (for his voice): newest first, longest first within a day."""
    out = []
    for key in keys:
        path = SOURCES[key]["db"]
        if not path.is_file():
            continue
        with connect(path) as con:
            for r in con.execute("SELECT f.id AS fid, f.path, f.published, f.url, group_concat(p.text, '\n') AS body "
                                 "FROM files f JOIN parts p ON p.file_id = f.id "
                                 f"WHERE f.status NOT IN {HIDDEN} AND p.status IN {READ_STATUSES} "
                                 "GROUP BY f.id ORDER BY f.published DESC, LENGTH(body) DESC LIMIT ?", (limit,)):
                if (r["body"] or "").strip():
                    out.append({"ref": f"D{r['fid']}", "source": key, "date": r["published"] or "", "url": r["url"] or "",
                                "text": r["body"][:max_chars]})
    return out
