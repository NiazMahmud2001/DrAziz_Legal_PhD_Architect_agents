"""Meaning search: every page (its English) and every legal email is cut into pieces of about 1,800
letters; OpenAI turns each piece into a list of 1,024 numbers (a vector). A question is turned into a
vector too, and the pieces whose numbers are closest are about the same thing, even without the same words.

Built once (python app.py vectors, or Settings -> Build) and then only for new or changed pages.
The vectors are kept in app.db (table vectors); for the search they are copied into a file on the
disk (DATA_DIR/vectors) and read from there, not held in RAM. Keyword search works without them.
"""
import hashlib
import os
import threading
import time

import numpy as np

import ai
import config
import store

CHUNK, OVERLAP, BATCH = 1800, 200, 64
_INDEX = {}          # kind -> (version, keys, matrix on the disk)
_INDEX_LOCK = threading.Lock()
_QUERIES = {}        # recent question vectors
_JOB = {"running": False, "done": 0, "total": 0, "cost": 0.0, "error": "", "finished": "", "lock": threading.Lock()}


def chunks(text):
    """Pieces of about CHUNK letters, cut at a paragraph or sentence end where possible, a little overlap."""
    text = (text or "").strip()
    if len(text) <= CHUNK:
        return [text] if text else []
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + CHUNK)
        if end < len(text):
            for mark in ("\n\n", "\n", ". ", "。", " "):
                cut = text.rfind(mark, start + CHUNK // 2, end)
                if cut > 0:
                    end = cut + len(mark)
                    break
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - OVERLAP, start + 1)
    return [c for c in out if c]


def _hash(text):
    return hashlib.sha1(f"{config.EMBED_MODEL}|{config.EMBED_DIMS}|{text}".encode()).hexdigest()


def _wanted():
    """Every piece that should have a vector: (kind, key, chunk number, text to embed)."""
    import emails
    import library

    if library.available():
        for path, no, label, body in library.all_parts():
            head = f"{library.shown(path)}, {label}\n"
            for k, piece in enumerate(chunks(body)):
                yield "doc", f"{path}#{no}", k, head + piece
    for fingerprint, head, body in emails.for_vectors():
        for k, piece in enumerate(chunks(body)):
            yield "email", fingerprint, k, head + piece


def plan():
    """How many pieces need a vector now, and about what it costs."""
    with store.db() as con:
        have = {(r["kind"], r["key"], r["chunk"]): r["hash"] for r in con.execute("SELECT kind, key, chunk, hash FROM vectors")}
    todo, keep, chars = [], set(), 0
    for kind, key, k, text in _wanted():
        keep.add((kind, key, k))
        if have.get((kind, key, k)) != _hash(text):
            todo.append((kind, key, k, text))
            chars += len(text)
    stale = [x for x in have if x not in keep]
    tokens = int(chars / 3.2)
    return {"todo": todo, "stale": stale, "have": len(have), "tokens": tokens,
            "cost": round(tokens * config.PRICE_EMBED / 1e6, 4)}


def build(progress=None):
    """Makes the missing vectors. progress(done, total) is called after each batch."""
    p = plan()
    with store.db() as con:
        con.executemany("DELETE FROM vectors WHERE kind=? AND key=? AND chunk=?", p["stale"])
    todo, done, spent_tokens = p["todo"], 0, 0
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        vecs, tokens = ai.embed([t[3] for t in batch])
        spent_tokens += tokens
        with store.db() as con:
            con.executemany("INSERT OR REPLACE INTO vectors(kind, key, chunk, hash, vec) VALUES(?, ?, ?, ?, ?)",
                            [(kind, key, k, _hash(text), np.asarray(v, dtype=np.float32).tobytes())
                             for (kind, key, k, text), v in zip(batch, vecs)])
        done += len(batch)
        if progress:
            progress(done, len(todo), spent_tokens * config.PRICE_EMBED / 1e6)
    cost = spent_tokens * config.PRICE_EMBED / 1e6
    if spent_tokens:
        store.add_usage("vectors", tokens_in=spent_tokens, cost=cost)
    store.set_setting("vectors_version", store.now())
    _INDEX.clear()
    return {"made": done, "removed": len(p["stale"]), "cost": round(cost, 4)}


def start_background():
    """Settings -> Build: runs build() in a thread; status() shows the progress."""
    with _JOB["lock"]:
        if _JOB["running"]:
            return False
        _JOB.update(running=True, done=0, total=0, cost=0.0, error="", finished="")

    def progress(done, total, cost):
        _JOB.update(done=done, total=total, cost=round(cost, 4))

    def work():
        try:
            result = build(progress)
            store.log("meaning search", f"built: {result['made']} new pieces, ${result['cost']}")
        except Exception as err:  # shown in Settings
            _JOB["error"] = str(err)[:300]
            store.log("meaning search", f"failed: {err}")
        finally:
            _JOB.update(running=False, finished=store.now())

    threading.Thread(target=work, daemon=True, name="vectors").start()
    return True


def status():
    with store.db() as con:
        rows = {r["kind"]: r["n"] for r in con.execute("SELECT kind, COUNT(*) n FROM vectors GROUP BY kind")}
    return {"docs": rows.get("doc", 0), "emails": rows.get("email", 0), "built": store.get_setting("vectors_version"),
            "job": {k: v for k, v in _JOB.items() if k != "lock"}}


def ready(kind):
    return config.AI_ON and _index(kind)[1] != []


def _index(kind):
    """(version, keys, matrix) for the search. The keys stay in RAM; the numbers are in a file on the disk
    (DATA_DIR/vectors), read through a memory map: the computer keeps only the parts it needs in memory, so a
    bigger library does not need more RAM. The file is made again after each build and after a restart."""
    version = store.get_setting("vectors_version") or ""
    hit = _INDEX.get(kind)
    if hit and hit[0] == version:
        return hit
    with _INDEX_LOCK:
        hit = _INDEX.get(kind)
        if hit and hit[0] == version:
            return hit
        _INDEX.pop(kind, None)  # the old map is let go, so its file can be deleted
        keys, matrix = _to_disk(kind)
        _INDEX[kind] = (version, keys, matrix)
        return _INDEX[kind]


def _to_disk(kind):
    """Copies the vectors of `kind` from app.db into a new .npy file, row by row, each made length 1.
    Returns (keys, read-only memory map), or ([], None) when there are none or they were made with other settings."""
    folder = config.DATA_DIR / "vectors"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{kind}_*.npy"):
        try:
            old.unlink()
        except OSError:  # Windows: still open by a search for a moment; deleted next time
            pass
    dims = config.EMBED_DIMS
    path = folder / f"{kind}_{os.getpid()}_{time.time_ns()}.npy"
    keys, usable, out = [], True, None
    with store.db() as con:
        con.execute("BEGIN")  # one snapshot: the count and the rows agree even while a build is writing
        try:
            n = con.execute("SELECT COUNT(*) FROM vectors WHERE kind=?", (kind,)).fetchone()[0]
            if n:
                out = np.lib.format.open_memmap(path, mode="w+", dtype=np.float32, shape=(n, dims))
                for r in con.execute("SELECT key, chunk, vec FROM vectors WHERE kind=? ORDER BY key, chunk", (kind,)):
                    vec = np.frombuffer(r["vec"], dtype=np.float32)
                    if vec.shape[0] != dims or len(keys) >= n:  # made with other settings: build again
                        usable = False
                        break
                    out[len(keys)] = vec / (np.linalg.norm(vec) + 1e-9)
                    keys.append((r["key"], r["chunk"]))
        finally:
            con.execute("COMMIT")
    if out is not None:
        out.flush()
        del out
    if not keys or not usable or len(keys) != n:
        path.unlink(missing_ok=True)
        return [], None
    return keys, np.load(path, mmap_mode="r")


def search(kind, query, k=30):
    """[(key, chunk, similarity)] of the pieces closest in meaning to the question."""
    _version, keys, matrix = _index(kind)
    if matrix is None or not query.strip():
        return []
    q = _QUERIES.get(query)
    if q is None:
        vec, tokens = ai.embed([query[:6000]])
        q = np.asarray(vec[0], dtype=np.float32)
        q /= np.linalg.norm(q) + 1e-9
        store.add_usage("vectors", tokens_in=tokens, cost=tokens * config.PRICE_EMBED / 1e6)
        if len(_QUERIES) > 300:
            _QUERIES.clear()
        _QUERIES[query] = q
    sims = matrix @ q
    top = np.argsort(-sims)[:k]
    return [(keys[i][0], keys[i][1], float(sims[i])) for i in top]
