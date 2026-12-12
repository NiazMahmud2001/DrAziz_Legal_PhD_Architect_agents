"""This app's own database (data/app.db): chats, meaning-search vectors, activity log, attached files, costs.

The papers themselves are in phd.db and papers.db (see library.py and papers.py). phd.db is only read, so it can be
replaced with a newer copy at any time without losing chats or uploaded papers.
"""
import json
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(
    id INTEGER PRIMARY KEY, title TEXT, created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY, chat_id INTEGER REFERENCES chats(id) ON DELETE CASCADE,
    role TEXT, content TEXT, sources TEXT, meta TEXT, created TEXT);
CREATE INDEX IF NOT EXISTS messages_chat ON messages(chat_id, id);
CREATE TABLE IF NOT EXISTS activity(
    id INTEGER PRIMARY KEY, at TEXT, ip TEXT, what TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS usage(
    id INTEGER PRIMARY KEY, at TEXT, kind TEXT, tokens_in INTEGER, tokens_cached INTEGER,
    tokens_out INTEGER, web_searches INTEGER, cost REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS vectors(
    kind TEXT, key TEXT, chunk INTEGER, hash TEXT, vec BLOB, PRIMARY KEY(kind, key, chunk));
CREATE TABLE IF NOT EXISTS uploads(
    id INTEGER PRIMARY KEY, chat_id INTEGER, name TEXT, kind TEXT, size INTEGER, path TEXT, text TEXT,
    status TEXT, reason TEXT, created TEXT);
CREATE INDEX IF NOT EXISTS uploads_chat ON uploads(chat_id);
-- themes.py: the map (a short summary of every part), his theme tree (every version kept), the tagging,
-- links from his articles / posts to his PhD papers, his voice profile, and his lectures
CREATE TABLE IF NOT EXISTS notes(
    ref TEXT PRIMARY KEY, file_id INTEGER, no INTEGER, source TEXT, path TEXT, label TEXT, hash TEXT,
    summary TEXT, keywords TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS theme_versions(id INTEGER PRIMARY KEY, created TEXT, note TEXT, tree TEXT, made_by TEXT);
CREATE TABLE IF NOT EXISTS part_themes(version INTEGER, ref TEXT, theme TEXT, PRIMARY KEY(version, ref, theme));
CREATE TABLE IF NOT EXISTS links(src TEXT, dst TEXT, score REAL, PRIMARY KEY(src, dst));
CREATE TABLE IF NOT EXISTS voice(id INTEGER PRIMARY KEY, created TEXT, profile TEXT, examples TEXT, cost REAL);
-- his own guide (he wrote it; uploaded on the Themes page): every version kept, the newest is used, an empty one = off
CREATE TABLE IF NOT EXISTS guide(id INTEGER PRIMARY KEY, created TEXT, name TEXT, text TEXT, words INTEGER);
CREATE TABLE IF NOT EXISTS lectures(
    id INTEGER PRIMARY KEY, created TEXT, updated TEXT, title TEXT, audience TEXT, minutes INTEGER, language TEXT,
    theme TEXT, outline TEXT);
-- book cards made here by the AI (Themes -> 5. Book cards): the book's name + reference, the card, the work so far
CREATE TABLE IF NOT EXISTS book_cards(
    file_id INTEGER PRIMARY KEY, sha TEXT, status TEXT, title TEXT, authors TEXT, year TEXT, reference TEXT,
    language TEXT, state TEXT, card TEXT, words INTEGER, cost REAL, made TEXT);
"""

_READY = {"done": False, "lock": threading.Lock()}


def now():
    return datetime.now().isoformat(timespec="seconds")


def norm(s):
    """For searching (the same as phd_ingest.py): no Arabic vowel marks or tatweel, one kind of alef,
    ة=ه, ى=ي, lower case."""
    s = re.sub("[ً-ٰٟـ]", "", s or "")
    return s.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"})).lower()


# Words that say nothing about which page is meant (English, Arabic after norm(), a little Spanish).
STOP = set("""a an the of in on at to for from by with and or but not no is are was were be been being am do does did
have has had this that these those it its he she they his her their them him me my we our you your i what who whom
which when where why how all any some each every there here than then so as if into about over under after before
please make give show tell list find search summarise summarize summary prepare write explain describe timeline
latest last first new old can could would should will shall may might must also only just more most very
في من على الى عن مع هذا هذه ذلك تلك التي الذي الذين ما ماذا هل او و ثم كل اي هو هي هم كان كانت قد لا ان بين عند حول
اخر اول عن لي لنا له لها كيف متى اين لماذا يا
el la los las de del y en un una que por con para se al lo""".split())


def search_words(query, limit=14):
    """The words of a question that are worth searching for (made plain with norm()).
    Words like 'the', 'what', 'في' are left out, unless nothing else is left."""
    words, seen = [], set()
    for w in re.findall(r"\w+", norm(query)):
        if (len(w) > 1 or w.isdigit()) and w not in seen:
            seen.add(w)
            words.append(w)
    return ([w for w in words if w not in STOP] or words)[:limit]


_AR_PREFIX = ("وال", "بال", "فال", "كال", "لل", "ال")


def variants(word):
    """Other forms that should match too: Arabic without ال / وال / بال ..., English without a plural s."""
    if re.match(r"[؀-ۿ]", word):
        for pre in _AR_PREFIX:
            if word.startswith(pre) and len(word) - len(pre) >= 3:
                return [word[len(pre):]]
        return []
    if word.isalpha() and len(word) >= 5 and word.endswith("s") and not word.endswith("ss"):
        return [word[:-1]]
    return []


def match_expr(words, joiner=" AND "):
    """An FTS5 MATCH for the words. Every word is quoted, so no word can break the query;
    its other forms match as prefixes ("احكام"* also finds احكامها)."""
    parts = []
    for w in words:
        alts = ['"' + w.replace('"', "") + '"'] + ['"' + v + '"*' for v in variants(w)]
        parts.append(alts[0] if len(alts) == 1 else "(" + " OR ".join(alts) + ")")
    return joiner.join(parts)


def _connect():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.APP_DB, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.create_function("norm", 1, norm, deterministic=True)
    return con


@contextmanager
def db():
    """A connection to app.db; commits at the end of the block."""
    if not _READY["done"]:
        with _READY["lock"]:
            if not _READY["done"]:
                con = _connect()
                con.execute("PRAGMA journal_mode=WAL")
                con.executescript(SCHEMA)
                cols = {r[1] for r in con.execute("PRAGMA table_info(lectures)")}   # his work: lectures + more
                for col, kind in (("kind", "TEXT DEFAULT 'lecture'"), ("slides", "TEXT DEFAULT ''")):
                    if col not in cols:
                        con.execute(f"ALTER TABLE lectures ADD COLUMN {col} {kind}")
                con.commit()
                con.close()
                _READY["done"] = True
    con = _connect()
    try:
        yield con
        con.commit()
    finally:
        con.close()


# --- settings -----------------------------------------------------------------------------------------
def get_setting(key, default=None):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key, value):
    with db() as con:
        con.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, value))


# --- activity log (who did what, for the Settings page) ------------------------------------------------
def log(what, detail="", ip=""):
    with db() as con:
        con.execute("INSERT INTO activity(at, ip, what, detail) VALUES(?, ?, ?, ?)", (now(), ip, what, detail[:500]))
        con.execute("DELETE FROM activity WHERE id <= (SELECT MAX(id) FROM activity) - 5000")


def activity(limit=200):
    with db() as con:
        return [dict(r) for r in con.execute("SELECT at, ip, what, detail FROM activity ORDER BY id DESC LIMIT ?",
                                             (limit,))]


# --- money spent on the AI -----------------------------------------------------------------------------
def add_usage(kind, tokens_in=0, tokens_cached=0, tokens_out=0, web_searches=0, cost=0.0):
    with db() as con:
        con.execute("INSERT INTO usage(at, kind, tokens_in, tokens_cached, tokens_out, web_searches, cost) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?)", (now(), kind, tokens_in, tokens_cached, tokens_out, web_searches, cost))


def usage_totals():
    today = datetime.now().strftime("%Y-%m-%d")
    month = today[:7]
    with db() as con:
        def total(where, args=()):
            r = con.execute(f"SELECT COUNT(*) n, COALESCE(SUM(cost), 0) c FROM usage WHERE {where}", args).fetchone()
            return {"requests": r["n"], "cost": round(r["c"], 4)}
        return {"today": total("at LIKE ?", (today + "%",)), "month": total("at LIKE ?", (month + "%",)),
                "all": total("1=1")}


# --- chats ---------------------------------------------------------------------------------------------
def new_chat(title):
    with db() as con:
        cur = con.execute("INSERT INTO chats(title, created, updated) VALUES(?, ?, ?)", (title[:120], now(), now()))
        return cur.lastrowid


def chat_exists(chat_id):
    with db() as con:
        return con.execute("SELECT 1 FROM chats WHERE id=?", (chat_id,)).fetchone() is not None


def list_chats(limit=300):
    with db() as con:
        return [dict(r) for r in con.execute("SELECT id, title, updated FROM chats ORDER BY updated DESC LIMIT ?",
                                             (limit,))]


def add_message(chat_id, role, content, sources=None, meta=None):
    with db() as con:
        cur = con.execute("INSERT INTO messages(chat_id, role, content, sources, meta, created) VALUES(?, ?, ?, ?, ?, ?)",
                          (chat_id, role, content, json.dumps(sources or [], ensure_ascii=False),
                           json.dumps(meta or {}, ensure_ascii=False), now()))
        con.execute("UPDATE chats SET updated=? WHERE id=?", (now(), chat_id))
        return cur.lastrowid


def messages(chat_id):
    with db() as con:
        rows = con.execute("SELECT id, role, content, sources, meta, created FROM messages WHERE chat_id=? ORDER BY id",
                           (chat_id,)).fetchall()
    out = []
    for r in rows:
        m = dict(r)
        m["sources"] = json.loads(m["sources"] or "[]")
        m["meta"] = json.loads(m["meta"] or "{}")
        out.append(m)
    return out


def rename_chat(chat_id, title):
    with db() as con:
        con.execute("UPDATE chats SET title=? WHERE id=?", (title[:120], chat_id))


def delete_chat(chat_id):
    with db() as con:
        con.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
        return con.execute("DELETE FROM chats WHERE id=?", (chat_id,)).rowcount
