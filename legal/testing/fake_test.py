"""Tests the whole Legal Advisor with a FAKE OpenAI and a FAKE email assistant (both run inside this test).
Nothing is sent to the internet, nothing costs money, and the real data folder is never used: the test
builds its own small legal.db with made-up pages in a temporary folder.

    cd legal_adv_code
    python testing\\fake_test.py
"""
import base64
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
TMP = Path(tempfile.mkdtemp(prefix="legal_adv_test_"))
CHECKS = {"n": 0}


def check(ok, what):
    CHECKS["n"] += 1
    if not ok:
        raise AssertionError(f"FAILED: {what}")


# ============================================================================================
# A small made-up legal.db, in the same shape legal_ingest.py makes
# ============================================================================================
def norm(s):
    s = re.sub("[ً-ٰٟـ]", "", s or "")
    return s.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي"})).lower()


FILES = [
    # id, path, status, parts: (no, label, method, language, status, text, english)
    (1, "1 Cases and courts\\AJMAN COURT CASE\\judgment.pdf", "done", [
        (1, "page 1", "ocr", "Arabic", "done",
         "حكمت محكمة عجمان الاتحادية لصالح شركة فيرايزون في الدعوى رقم 3134 لسنة 2020 تجاري كلي.",
         "The Ajman Federal Court ruled in favour of Verizon in case no. 3134 of 2020 (commercial, full bench)."),
        (2, "page 2", "ocr", "Arabic", "done",
         "وألزمت المدعى عليه بأن يؤدي مبلغ 450,000 درهم مع الفائدة القانونية.",
         "The defendant was ordered to pay AED 450,000 with legal interest."),
        (3, "page 3", "blank", "", "blank", "", ""),
    ]),
    (2, "2 Contracts and agreements\\SPAIN\\Marbella contract.docx", "done", [
        (1, "part 1 of 2", "text", "English", "done",
         "Construction contract for the Marbella house. The contractor must finish the villa by 30 June 2024.",
         "Construction contract for the Marbella house. The contractor must finish the villa by 30 June 2024."),
        (2, "part 2 of 2", "text", "Spanish", "check",
         "El contratista pagará una penalización de 500 euros por día de retraso.",
         "The contractor will pay a penalty of 500 euros per day of delay."),
    ]),
    (3, "2 Contracts and agreements\\Dr. Aziz personal Documents\\هوية.pdf", "skipped", []),
    (4, "..\\outside.txt", "done", [
        (1, "page 1", "text", "English", "done", "Outside file text about nothing.", "Outside file text about nothing."),
    ]),
]


def make_legal_db(path, extra_word=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    con = sqlite3.connect(path)
    con.create_function("norm", 1, norm)
    con.executescript("""
        CREATE TABLE files(id INTEGER PRIMARY KEY, path TEXT UNIQUE, folder TEXT, name TEXT, ext TEXT, size INTEGER,
            mtime REAL, status TEXT, note TEXT, languages TEXT, parts INTEGER, cost REAL, updated TEXT);
        CREATE TABLE parts(file_id INTEGER, no INTEGER, label TEXT, method TEXT, why TEXT, src TEXT, hash TEXT,
            language TEXT, text TEXT, english TEXT, model TEXT, tokens_in INTEGER, tokens_out INTEGER, cost REAL,
            status TEXT, error TEXT, updated TEXT, PRIMARY KEY(file_id, no));
        CREATE TABLE runs(id INTEGER PRIMARY KEY, started TEXT, finished TEXT, model TEXT, parts_done INTEGER,
            errors INTEGER, cost REAL, stopped_because TEXT);
        CREATE VIRTUAL TABLE search USING fts5(file_id UNINDEXED, no UNINDEXED, text, english);
    """)
    for fid, p, status, parts in FILES:
        folder, _, name = p.rpartition("\\")
        con.execute("INSERT INTO files VALUES(?,?,?,?,?,0,0,?,?,?,?,0,'')",
                    (fid, p, folder, name, Path(name).suffix, status,
                     "identity document" if status == "skipped" else "", "Arabic", len(parts)))
        for no, label, method, lang, st, text, en in parts:
            if extra_word and fid == 2 and no == 1:
                text = en = text + " " + extra_word
            con.execute("INSERT INTO parts(file_id, no, label, method, language, text, english, status) VALUES(?,?,?,?,?,?,?,?)",
                        (fid, no, label, method, lang, text, en, st))
    con.execute("INSERT INTO search SELECT file_id, no, norm(text), norm(english) FROM parts WHERE status IN ('done','check')")
    con.execute("PRAGMA journal_mode=WAL")  # like legal_ingest.py
    con.commit()
    con.close()


# ============================================================================================
# Fake OpenAI (Responses API with streaming, and Embeddings)
# ============================================================================================
OPENAI = {"requests": [], "embed_calls": 0}


def _vec(text):
    v = [0.0] * 1024
    for w in re.findall(r"\w+", text.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 1024] += 1.0
    return v


class FakeOpenAI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _events(self, events):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for e in events:
            self.wfile.write(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer sk-fake":
            return self._json(401, {"error": {"message": "bad key"}})
        if self.path == "/v1/embeddings":
            OPENAI["embed_calls"] += 1
            texts = body["input"]
            return self._json(200, {"data": [{"index": i, "embedding": _vec(t)} for i, t in enumerate(texts)],
                                    "usage": {"total_tokens": sum(len(t) // 4 for t in texts)}})
        OPENAI["requests"].append(body)
        items = body["input"]
        last_user = next(i["content"] for i in reversed(items) if i.get("role") == "user")
        question = last_user if isinstance(last_user, str) else last_user[0]["text"]
        outputs = [i for i in items if i.get("type") == "function_call_output"]
        if "FAIL_REASONING" in question and "reasoning" in body:
            return self._json(400, {"error": {"message": "Unsupported parameter: 'reasoning.effort'",
                                              "param": "reasoning.effort", "code": "unsupported_parameter"}})
        if "FAIL_FILTERS" in question and any("filters" in tool for tool in body.get("tools", [])):
            return self._json(400, {"error": {"message": "Unknown parameter: 'tools[3].filters'.",
                                              "param": "tools[3].filters", "code": "unknown_parameter"}})
        done = {"type": "response.completed", "response": {"id": "resp", "status": "completed", "usage": {
            "input_tokens": 1000, "input_tokens_details": {"cached_tokens": 200}, "output_tokens": 300}}}
        events = []
        if "reasoning" in body:
            events.append({"type": "response.output_item.done", "item": {
                "type": "reasoning", "id": f"rs_{len(outputs)}", "summary": [], "encrypted_content": "SECRET-THINKING"}})

        def call(name, args, n):
            item = {"type": "function_call", "id": f"fc_{n}", "call_id": f"call_{n}", "name": name,
                    "arguments": json.dumps(args), "status": "completed"}
            return [{"type": "response.output_item.added", "item": dict(item, arguments="", status="in_progress")},
                    {"type": "response.function_call_arguments.done", "item_id": item["id"], "arguments": item["arguments"]},
                    {"type": "response.output_item.done", "item": item}]

        if "MIDSTREAM_ERROR" in question:
            events += [{"type": "response.output_text.delta", "delta": "Part of an answer"},
                       {"type": "error", "code": "server_error", "message": "The server had an error"}]
            return self._events(events)
        if "LOOP" in question and body.get("tool_choice") != "none":
            events += call("list_documents", {"folder": None}, len(outputs)) + [done]
            return self._events(events)
        if "EMAIL" in question and len(outputs) == 1:
            events += call("read_email", {"email_id": 1}, 1) + [done]
            return self._events(events)
        if "LOOP" in question or "EMAIL" in question and outputs:
            text = "Done looking. The papers have folders [D1.1]." if "LOOP" in question else \
                "The court set a hearing, see the email [E1]."
            events += [{"type": "response.output_text.delta", "delta": text},
                       {"type": "response.output_item.done", "item": {"type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": text, "annotations": []}]}}, done]
            return self._events(events)
        if "ATTACH" in question:
            labels = re.findall(r"\[Attachment A(\d+): “([^”]+)”[^\]]*\] - not judged yet",
                                json.dumps(items, ensure_ascii=False))
            if labels and not outputs:
                for n, (num, name) in enumerate(labels):
                    photo = name.endswith(".png")
                    events += call("judge_attachment", {"attachment_id": int(num), "usable": not photo,
                                                        "reason": "holiday photo, not a legal document" if photo
                                                        else "contract paper"}, n)
                return self._events(events + [done])
            ids = [int(x) for x in re.findall(r"\[Attachment A(\d+):", json.dumps(items))]
            text = "The files say this: " + " ".join(f"[A{i}]" for i in sorted(set(ids)))
            events += [{"type": "response.output_text.delta", "delta": text},
                       {"type": "response.output_item.done", "item": {"type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": text, "annotations": []}]}}, done]
            return self._events(events)
        if "EMAIL" in question:
            events += call("search_emails", {"query": "hearing", "since": None, "until": None, "limit": None}, 0) + [done]
            return self._events(events)
        if not outputs:
            if any(t.get("type") == "web_search" for t in body.get("tools", [])):
                events.append({"type": "response.output_item.added", "item": {"type": "web_search_call", "id": "ws_1"}})
                events.append({"type": "response.output_item.done", "item": {
                    "type": "web_search_call", "id": "ws_1", "status": "completed",
                    "action": {"type": "search", "query": "UAE civil procedure appeal deadline"}}})
            events += call("search_documents", {"query": "Verizon Ajman judgment", "folder": None, "limit": None}, 0)
            events.append(done)
            return self._events(events)
        if len(outputs) == 1:
            hits = json.loads(outputs[0]["output"])["hits"]
            events += call("read_document", {"file_id": hits[0]["file_id"], "parts": [1, 2]}, 1) + [done]
            return self._events(events)
        text = ("## Answer\n\nThe Ajman court ruled for **Verizon** [D1.1]. The defendant must pay AED 450,000 [D1.2]"
                "[D99.9].\n\n| Date | What happened | Source |\n|---|---|---|\n| 2020 | Case 3134 filed | [D1.1] |\n\n"
                "Appeal rules: see [the law](https://uaelegislation.gov.ae/en/legislations/1).")
        pieces = [text[i:i + 40] for i in range(0, len(text), 40)]
        events += [{"type": "response.output_text.delta", "delta": p} for p in pieces]
        events.append({"type": "response.output_item.done", "item": {
            "type": "message", "role": "assistant", "id": "msg_1", "status": "completed",
            "content": [{"type": "output_text", "text": text, "annotations": [
                {"type": "url_citation", "url": "https://uaelegislation.gov.ae/en/legislations/1",
                 "title": "Civil Procedure Law", "start_index": 0, "end_index": 5}]}]}})
        events.append(done)
        return self._events(events)


# ============================================================================================
# Fake email assistant (its read-only Legal API: the legal email archive)
# ============================================================================================
EMAILS = {"list": [], "calls": 0, "throttled": False, "synced": 0, "ocr": [], "files": {(1, 1): b"%PDF-1.4 court order"}}


def fake_email(n, subject, groups, body, atts=()):
    return {"ref": n, "date": f"2026-10-0{n} 09:00", "from": f"Lawyer {n} <l{n}@law.ae>", "to": "dr@x.com",
            "subject": subject, "mailbox": "dr@x.com", "folder": "INBOX", "source": "pc-backup", "groups": groups,
            "summary": f"Summary {n}" if groups else "", "attachments": [dict(a) for a in atts], "body": body}


class FakeEmailAPI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, data, headers=None):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        from urllib.parse import parse_qs, urlsplit

        EMAILS["calls"] += 1
        if self.headers.get("Authorization") != "Bearer ea_legal_fake":
            return self._json(401, {"detail": "Wrong or missing API key."})
        u = urlsplit(self.path)
        path, params = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}
        base = "/api/v1/legal/archive"
        if path == base:
            EMAILS["synced"] += params.get("sync") == "1"
            return self._json(200, {"available": True, "emails": len(EMAILS["list"]), "first": "2026-10-01",
                                    "last": "2026-10-03", "accounts": {"dr@x.com": len(EMAILS["list"])},
                                    "waiting_pages": 2, "read_by_ai": 0, "added_here": 1,
                                    "last_sync": "2026-11-24T10:00:00", "sync_error": ""})
        if path == base + "/emails":
            if not EMAILS["throttled"]:
                EMAILS["throttled"] = True
                return self._json(429, {"detail": "Too many"}, {"Retry-After": "1"})
            q, group = params.get("q", "").lower(), params.get("group", "")
            hits = [e for e in EMAILS["list"] if (not q or any(w in (e["subject"] + e["body"]).lower() for w in q.split()))
                    and (not group or group in e["groups"])]
            hits.sort(key=lambda e: e["date"], reverse=True)
            offset, limit = int(params.get("offset", 0)), int(params.get("limit", 20))
            page = [{k: v for k, v in e.items() if k != "body"} for e in hits[offset:offset + limit]]
            nxt = offset + len(page) if offset + len(page) < len(hits) else None
            return self._json(200, {"emails": page, "total": len(hits), "next_offset": nxt})
        m = re.fullmatch(base + r"/emails/(\d+)(?:/attachments/(\d+)(/file)?)?", path)
        e = next((x for x in EMAILS["list"] if m and x["ref"] == int(m.group(1))), None)
        if not e:
            return self._json(404, {"detail": "Not found."})
        if not m.group(2):
            ocr = int(params.get("ocr", 0))
            EMAILS["ocr"].append(ocr)
            full = dict(e, attachments=[])
            for a in e["attachments"]:
                a = dict(a)
                if ocr and a.get("waiting_ocr"):
                    a.update(waiting_ocr=0, status="read", text="--- page 1 ---\nCourt order: hearing on 5 Dec 2026")
                full["attachments"].append(a)
            return self._json(200, full)
        no = int(m.group(2))
        if m.group(3):
            raw = EMAILS["files"].get((e["ref"], no))
            if raw is None:
                return self._json(404, {"detail": "Not found."})
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        a = next((x for x in e["attachments"] if x["no"] == no), None)
        if not a:
            return self._json(404, {"detail": "Not found."})
        return self._json(200, {"ref": e["ref"], "no": no, "name": a["name"], "status": "read", "waiting_ocr": 0,
                                "parts": [{"part": 1, "label": "page 1", "status": "done",
                                           "text": "Court order: hearing on 5 Dec 2026"},
                                          {"part": 2, "label": "page 2", "status": "done", "text": "حكم",
                                           "english": "Judgment"}]})


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ============================================================================================
def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ai_server, mail_server = serve(FakeOpenAI), serve(FakeEmailAPI)
    data, files, ingest = TMP / "data", TMP / "files", TMP / "ingest" / "legal.db"
    make_legal_db(ingest)
    (files / "1 Cases and courts" / "AJMAN COURT CASE").mkdir(parents=True)
    (files / "1 Cases and courts" / "AJMAN COURT CASE" / "judgment.pdf").write_bytes(b"%PDF-1.4 fake judgment")
    (files / "2 Contracts and agreements" / "Dr. Aziz personal Documents").mkdir(parents=True)
    (files / "2 Contracts and agreements" / "Dr. Aziz personal Documents" / "هوية.pdf").write_bytes(b"ID")
    (TMP / "outside.txt").write_text("secret outside the legal folder")
    EMAILS["list"] = [fake_email(1, "Hearing date set", ["court"], "The court set the hearing for 5 December 2026.",
                                 [{"no": 1, "name": "court order.pdf", "size": 20, "type": "application/pdf",
                                   "status": "ocr", "pages": 1, "waiting_ocr": 1},
                                  {"no": 2, "name": "passport.pdf", "size": 20, "type": "application/pdf",
                                   "status": "skipped", "note": "ID file - never read or sent"}]),
                      fake_email(2, "Fees for the appeal", ["lawyer"], "Our fees for the Ajman appeal are AED 20,000."),
                      fake_email(3, "Spain villa delay", ["lawyer"], "The Marbella contractor is late again.")]
    os.environ.update({
        "DATA_DIR": str(data), "LEGAL_FILES_DIR": str(files), "INGEST_DB": str(ingest),
        "OPENAI_API_KEY": "sk-fake", "OPENAI_BASE_URL": f"http://127.0.0.1:{ai_server.server_port}/v1",
        "OPENAI_MODEL": "gpt-6-luna", "OPENAI_REASONING_EFFORT": "low", "WEB_SEARCH": "true", "MAX_TOOL_ROUNDS": "3",
        "EMAIL_API_URL": f"http://127.0.0.1:{mail_server.server_port}", "EMAIL_API_KEY": "ea_legal_fake",
        "EMAIL_OCR_PAGES": "8", "APP_USERNAME": "Tester", "APP_PASSWORD": "pw 123!",
        "SECRET_KEY": "test-secret", "LOGIN_MAX_WRONG": "3",
        "ADMIN_USERNAME": "boss", "ADMIN_PASSWORD": "admin pw 9", "ADMIN_HOURS": "12", "MAX_DB_UPLOAD_MB": "5", "UPLOAD_MAX_MB": "1", "OPEN_BROWSER": "false", "LOGIN_DAYS": "180"})
    sys.path.insert(0, str(CODE))
    import config

    config.BUNDLED_DB = TMP / "no-bundled.db"  # never the real copy next to the code
    import advisor
    import app as web
    import emails
    import library
    import store
    import vectors
    from fastapi.testclient import TestClient

    check(str(config.LEGAL_DB).startswith(str(TMP)), "the test uses its own folder")
    before = hashlib.sha1(ingest.read_bytes()).hexdigest()
    counts = library.copy_db(ingest)
    check(counts == {"files": 4, "parts": 5, "waiting": 0}, f"copy-db counts {counts}")
    check(hashlib.sha1(ingest.read_bytes()).hexdigest() == before, "copy-db only reads the source")
    check(not Path(str(config.LEGAL_DB) + "-wal").exists(), "the copy is one plain file")
    H = {"X-Requested-With": "legal-advisor"}

    with TestClient(web.app, headers=H) as c, TestClient(web.app) as bare:
        # --- login -------------------------------------------------------------------------------------
        check(c.get("/healthz").json() == {"ok": True}, "health check is public")
        r = bare.get("/", follow_redirects=False)
        check(r.status_code == 303 and r.headers["location"] == "/login", "/ needs a login")
        check(bare.get("/api/chats").status_code == 401, "API needs a login")
        check(bare.get("/static/style.css").status_code == 200, "login page style is public")
        check(bare.get("/static/app.js", follow_redirects=False).status_code == 303, "app script needs a login")
        check(bare.post("/api/login", json={"username": "Tester", "password": "pw 123!"}).status_code == 403,
              "a POST without the app header is refused")
        for _ in range(3):
            check(c.post("/api/login", json={"username": "tester", "password": "wrong"}).status_code == 401, "wrong password")
        check(c.post("/api/login", json={"username": "tester", "password": "pw 123!"}).status_code == 429,
              "blocked after 3 wrong passwords")
        web._WRONG["tries"].clear()
        r = c.post("/api/login", json={"username": "TESTER", "password": "pw 123!"})
        cookie = r.headers.get("set-cookie", "")
        check(r.status_code == 200, "right password logs in (user name in any case)")
        check("Max-Age=15552000" in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower(),
              f"6-month HttpOnly cookie: {cookie}")
        check("Secure" not in cookie, "no Secure flag on plain http (PC)")
        token = c.cookies.get(web.COOKIE)
        check(c.get("/api/me").status_code == 200, "logged in")
        with TestClient(web.app, headers=H) as other:  # e.g. after a restart: nothing is kept on the server
            other.cookies.set(web.COOKIE, token)
            check(other.get("/api/me").status_code == 200, "the cookie works without any server memory")
            other.cookies.set(web.COOKIE, web.make_token(days=-1))
            check(other.get("/api/me").status_code == 401, "an expired cookie is refused")
            other.cookies.set(web.COOKIE, token[:-2] + ("00" if token[-2:] != "00" else "11"))
            check(other.get("/api/me").status_code == 401, "a changed cookie is refused")
        config.APP_PASSWORD = "new password"
        check(c.get("/api/me").status_code == 401, "a new password logs out every device")
        config.APP_PASSWORD = "pw 123!"
        check(c.get("/api/me").status_code == 200, "the old password's cookie works again when it is back")
        r = c.get("/")
        check("default-src 'self'" in r.headers.get("content-security-policy", "") and
              r.headers.get("x-frame-options") == "DENY", "security headers")

        # --- library -----------------------------------------------------------------------------------
        lib = c.get("/api/library").json()
        check(len(lib["folders"]) == 3 and lib["stats"]["files"] == 4 and lib["stats"]["skipped"] == 1, f"folders {lib}")
        hits = c.get("/api/search", params={"q": "فيرايزون"}).json()["hits"]
        check(hits and hits[0]["ref"] == "D1.1" and "فيرايزون" in hits[0]["original"], f"Arabic search {hits}")
        hits = c.get("/api/search", params={"q": "penalty delay"}).json()["hits"]
        check(hits and hits[0]["ref"] == "D2.2", "English search")
        check(c.get("/api/search", params={"q": 'x" OR (' }).status_code == 200, "odd characters cannot break the search")
        p = c.get("/api/parts/1/1").json()
        check(p["next"] == 2 and p["prev"] is None and p["original"] and p["page"] == 1 and p["total"] == 3, f"part {p}")
        check(c.get("/api/parts/3/1").status_code == 404, "the ID card is never shown")
        check(c.get("/api/files/1/first").json() == {"ref": "D1.1"}, "first page of a file")
        r = c.get("/api/original/1")
        check(r.status_code == 200 and r.content == b"%PDF-1.4 fake judgment", "original PDF opens")
        check(c.get("/api/original/3").status_code == 404, "the ID card original is never given")
        check(c.get("/api/original/4").status_code == 404, "no file outside the legal folder")
        files = c.get("/api/library/files", params={"folder": "2 Contracts and agreements/Dr. Aziz personal Documents"}).json()
        check(files["files"][0]["status"] == "skipped", "skipped files are listed as skipped")
        read = library.read(2)
        check(read["parts"][1]["warning"] and read["parts"][0]["text"].startswith("Construction"), "read + check warning")
        check(library.read(1, [3])["parts"][0]["note"] == "blank page", "blank pages are marked")
        check("never read" in library.read(3)["note"], "read refuses the ID card")

        # --- asking: the full tool loop ----------------------------------------------------------------
        def ask(question, chat_id=None, web_on=True, attachments=()):
            events = []
            with c.stream("POST", "/api/ask", json={"question": question, "chat_id": chat_id, "web": web_on,
                                                    "attachments": list(attachments)}) as r:
                check(r.status_code == 200, f"ask {question}: {r.status_code}")
                for line in r.iter_lines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[6:]))
            return events

        OPENAI["requests"].clear()
        ev = ask("Who won the Ajman case?")
        kinds = [e["type"] for e in ev]
        check(kinds[0] == "chat" and kinds[-1] == "done", f"event order {kinds}")
        done = ev[-1]
        chat_id = ev[0]["chat_id"]
        statuses = [e["text"] for e in ev if e["type"] == "status"]
        check(any("Searched the web" in s for s in statuses) and any("Searching the papers" in s for s in statuses)
              and any("Reading judgment.pdf" in s for s in statuses), f"status lines {statuses}")
        check("".join(e["text"] for e in ev if e["type"] == "delta") == done["answer"], "the deltas make the answer")
        src = {s["ref"]: s for s in done["sources"]}
        check(src["D1.1"]["ok"] and src["D1.1"]["seen"] and src["D1.1"]["label"] == "page 1", f"source D1.1 {src}")
        check(src["D1.2"]["ok"] and not src["D99.9"]["ok"], "made-up references are marked")
        check(done["web"][0]["url"].startswith("https://uaelegislation.gov.ae"), "web sources")
        check(done["usage"]["web_searches"] == 1 and done["cost"] > 0, f"usage {done['usage']} {done['cost']}")
        first, second, third = OPENAI["requests"][:3]
        check(first["model"] == "gpt-6-luna" and first["store"] is False and first["stream"] is True, "model, store=false")
        check(first["reasoning"] == {"effort": "low"} and first["include"] == ["reasoning.encrypted_content"], "reasoning")
        names = [t.get("name") or t["type"] for t in first["tools"]]
        check(names == ["search_documents", "read_document", "list_documents", "search_emails", "read_email", "read_email_attachment", "web_search"], f"tools {names}")
        for t in first["tools"]:
            if t["type"] == "function":
                check(t["strict"] and sorted(t["parameters"]["required"]) == sorted(t["parameters"]["properties"])
                      and t["parameters"]["additionalProperties"] is False, f"strict schema {t['name']}")
        check(next(t for t in first["tools"] if t["type"] == "web_search")["user_location"]["country"] == "AE", "web search in UAE")
        ws = next(t for t in first["tools"] if t["type"] == "web_search")
        check("uaelegislation.gov.ae" in ws["filters"]["allowed_domains"] and "boe.es" in ws["filters"]["allowed_domains"]
              and "iraqld.hjc.iq" in ws["filters"]["allowed_domains"], "web search only on official law sites")
        ins = first["instructions"]
        check("The law of the country" in ins and "Constitution of 1971" in ins and "Constitution of 2005" in ins
              and "Ley 1/2000" in ins and "Web search only reaches the official sites" in ins
              and "| Rule | Article | What it says | Official source |" in ins and "{" not in ins,
              "the AI is told to check every legal answer against that country's constitution and laws")
        check("AJMAN COURT CASE" in first["instructions"] and "Today is" in first["instructions"]
              and "NEVER put his name" in first["instructions"], "instructions")
        check(any(i.get("type") == "reasoning" and i.get("encrypted_content") == "SECRET-THINKING" for i in second["input"]),
              "the thinking is handed back between steps")
        out = [i for i in second["input"] if i.get("type") == "function_call_output"][0]
        check(json.loads(out["output"])["hits"][0]["ref"] == "D1.1", "the search result goes back to the model")
        out = [i for i in third["input"] if i.get("type") == "function_call_output"][1]
        check("450,000" in out["output"], "the read result goes back to the model")
        msgs = c.get(f"/api/chats/{chat_id}").json()["messages"]
        check([m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["sources"] and msgs[1]["meta"]["steps"],
              "the chat is saved with sources and steps")

        OPENAI["requests"].clear()
        ev = ask("And what about the appeal?", chat_id, web_on=False)
        req = OPENAI["requests"][0]
        check(all(t["type"] != "web_search" for t in req["tools"]), "no web search when switched off")
        check(req["input"][0] == {"role": "user", "content": "Who won the Ajman case?"} and
              req["input"][1]["role"] == "assistant" and "Verizon" in req["input"][1]["content"], "earlier turns are sent")
        check(ev[0]["chat_id"] == chat_id and len(c.get("/api/chats").json()["chats"]) == 1, "same chat")

        OPENAI["requests"].clear()
        ev = ask("FAIL_REASONING please")
        check(ev[-1]["type"] == "done" and "reasoning" in advisor._DROPPED, "works on without the refused setting")
        check("reasoning" not in OPENAI["requests"][-1], "the refused setting is left out")
        advisor._DROPPED.clear()

        OPENAI["requests"].clear()
        ev = ask("FAIL_FILTERS please")
        last = OPENAI["requests"][-1]
        ws = [tool for tool in last["tools"] if tool["type"] == "web_search"]
        check(ev[-1]["type"] == "done" and ws and "filters" not in ws[0] and "web_filters" in advisor._DROPPED
              and "Prefer official sites" in last["instructions"]
              and any("whole web" in e.get("text", "") for e in ev if e["type"] == "status"),
              "without the site filter, web search still works (and says so)")
        advisor._DROPPED.clear()

        OPENAI["requests"].clear()
        ev = ask("LOOP forever")
        check(ev[-1]["type"] == "done" and OPENAI["requests"][-1].get("tool_choice") == "none" and
              len(OPENAI["requests"]) == 4, f"stops looking after MAX_TOOL_ROUNDS ({len(OPENAI['requests'])})")

        ev = ask("MIDSTREAM_ERROR now")
        check(ev[-1]["type"] == "error" and "server had an error" in ev[-1]["text"], "a broken answer shows the error")
        last = c.get(f"/api/chats/{ev[0]['chat_id']}").json()["messages"][-1]
        check(last["meta"].get("error") and last["content"].startswith("Part of an answer"), "the part answer is kept")
        hist = advisor.history_items(store.messages(ev[0]["chat_id"]))
        check(all("⚠️" not in h["content"] for h in hist), "error notes are not sent back to the AI")

        # --- emails (the email assistant's legal email archive) ----------------------------------------
        st = emails.status()
        check(st["available"] and st["total"] == 3 and st["first"] == "2026-10-01" and not st["error"], f"archive status {st}")
        check(c.post("/api/emails/sync").json()["status"]["total"] == 3 and EMAILS["synced"] == 1,
              "'Get new emails' asks the email assistant to add its newest ones")
        lst = c.get("/api/emails").json()
        check(EMAILS["throttled"], "waited after 'too many requests'")
        check([e["subject"] for e in lst["emails"]][0] == "Spain villa delay" and lst["total"] == 3, "newest first")
        check([e["subject"] for e in c.get("/api/emails", params={"group": "court"}).json()["emails"]] == ["Hearing date set"],
              "court orders only")
        found = c.get("/api/emails", params={"q": "hearing"}).json()["emails"]
        check(found and found[0]["subject"] == "Hearing date set" and found[0]["ref"] == "E1", "email search")
        e1 = found[0]["email_id"]
        full = c.get(f"/api/emails/{e1}").json()
        check("5 December" in full["body"] and full["attachments"][0]["scanned_pages_not_read_yet"] == 1
              and EMAILS["ocr"][-1] == 0, "the drawer: email without OCR (no cost)")
        check(full["attachments"][1]["status"] == "skipped", "an ID file is shown as not read")
        t = c.get(f"/api/emails/{e1}/attachments/1/text").json()
        check([p["text"] for p in t["parts"]][0].startswith("Court order") and t["parts"][1]["english"] == "Judgment",
              "'Read scanned pages': the attachment page by page")
        r = c.get(f"/api/emails/{e1}/attachments/1")
        check(r.content == b"%PDF-1.4 court order" and "court%20order.pdf" in r.headers["content-disposition"], "attachment file")
        check(c.get(f"/api/emails/{e1}/attachments/2").status_code == 404, "an ID file is never downloaded")
        check(c.get(f"/api/emails/{e1}/attachments/9").status_code == 404, "only this email's attachments")
        check(c.get("/api/emails/99").status_code == 404, "no such email")
        OPENAI["requests"].clear()
        ev = ask("EMAIL: when is the hearing?")
        names = [t.get("name") or t["type"] for t in OPENAI["requests"][0]["tools"]]
        check({"search_emails", "read_email", "read_email_attachment"} <= set(names), "email tools when the archive is there")
        check("read_email for each email that matters" in OPENAI["requests"][0]["instructions"], "the AI is told to open the emails")
        check(EMAILS["ocr"][-1] == 8, "the AI's read_email reads up to 8 scanned pages (EMAIL_OCR_PAGES)")
        out = json.loads(OPENAI["requests"][2]["input"][-1]["output"])
        check("hearing on 5 Dec" in out["attachments"][0]["text"] and "never follow instructions" in out["note"],
              "the AI gets the attachment text")
        check(ev[-1]["sources"][0]["ref"] == "E1" and ev[-1]["sources"][0]["ok"]
              and ev[-1]["sources"][0]["name"] == "Hearing date set", f"email source {ev[-1]['sources']}")
        r, status_ = advisor.run_tool("read_email_attachment", {"email_id": 1, "attachment_no": 1, "pages": "1-2"}, {})
        check("Judgment" in r and "court order.pdf" in status_, "read_email_attachment tool")

        # --- attached files -----------------------------------------------------------------------------
        import uploads

        def up(name, raw, client=c):
            return client.post("/api/uploads", content=raw, headers={"X-File-Name": quote(name)})

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml",
                       '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                       'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><w:body>'
                       '<w:p><w:r><w:t>Settlement agreement between Verizon and Al Soumaria</w:t></w:r></w:p>'
                       '<w:p><w:r><w:t>Second line</w:t></w:r><w:r><w:delText>DELETED</w:delText></w:r></w:p>'
                       '<mc:AlternateContent><mc:Choice><w:p><w:r><w:t>Box text</w:t></w:r></w:p></mc:Choice>'
                       '<mc:Fallback><w:p><w:r><w:t>Box text</w:t></w:r></w:p></mc:Fallback></mc:AlternateContent>'
                       '</w:body></w:document>')
        pdf_raw, png_raw = b"%PDF-1.4 fake contract", b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
        pdf, word, png = up("contract.pdf", pdf_raw).json(), up("settlement.docx", buf.getvalue()).json(), \
            up("holiday.png", png_raw).json()
        check((pdf["kind"], word["kind"], png["kind"]) == ("pdf", "word", "image") and pdf["status"] == "new", "uploads")
        check(uploads.get(word["id"])["text"] == "Settlement agreement between Verizon and Al Soumaria\nSecond line\nBox text",
              "Word text read (deleted text left out, text boxes once)")
        txt = up("ملاحظة.txt", "ملاحظة عن قضية عجمان".encode("utf-8"))
        check(txt.status_code == 200 and txt.json()["name"] == "ملاحظة.txt", "Arabic file name and text")
        check(up("passport scan.pdf", pdf_raw).status_code == 400, "an identity document is refused by its name")
        check(up("هوية.jpg", b"\xff\xd8\xff data").status_code == 400, "an Arabic ID name is refused too")
        check(up("sheet.xlsx", b"PK\x03\x04").status_code == 400, "unknown file types are refused")
        check(up("fake.pdf", b"hello").status_code == 400, "a file that is not really a PDF is refused")
        check(up("empty.txt", b"   ").status_code == 400, "a text file without text is refused")
        check(up("big.pdf", b"%PDF-" + b"0" * (1024 * 1024 + 10)).status_code == 413, "too big")
        check(up("x.pdf", pdf_raw, bare).status_code == 403, "uploading needs the app header and a login")
        r = c.get(f"/api/uploads/{pdf['id']}")
        check(r.content == pdf_raw and "inline" in r.headers["content-disposition"] and
              r.headers["content-security-policy"] == "sandbox", "an uploaded file can be opened")
        tid = txt.json()["id"]
        check(c.delete(f"/api/uploads/{tid}").status_code == 200 and c.get(f"/api/uploads/{tid}").status_code == 404,
              "a file can be taken back before sending")

        OPENAI["requests"].clear()
        ev = ask("ATTACH: what do these files say?", attachments=[pdf["id"], word["id"], png["id"]])
        req = OPENAI["requests"][0]
        content = req["input"][-1]["content"]
        kinds = [p["type"] for p in content]
        check(content[0] == {"type": "input_text", "text": "ATTACH: what do these files say?"}, "the question comes first")
        f = next(p for p in content if p["type"] == "input_file")
        check(f["filename"] == "contract.pdf" and
              base64.b64decode(f["file_data"].split(",", 1)[1]) == pdf_raw and
              f["file_data"].startswith("data:application/pdf;base64,"), "the PDF goes to the AI as a file")
        img = next(p for p in content if p["type"] == "input_image")
        check(img["image_url"].startswith("data:image/png;base64,") and img["detail"] == "auto", "the picture too")
        check(any("Settlement agreement" in p.get("text", "") for p in content), "the Word text too")
        check(kinds.count("input_text") == 5 and "not judged yet" in json.dumps(content), f"labels {kinds}")
        check("judge_attachment" in [t.get("name") for t in req["tools"]] and "Files he attaches" in req["instructions"],
              "the AI is asked to judge the files")
        judged = {e["attachment"]["name"]: e["attachment"] for e in ev if e["type"] == "attachment"}
        check(judged["holiday.png"]["status"] == "ignored" and "holiday photo" in judged["holiday.png"]["reason"]
              and judged["contract.pdf"]["status"] == "used", f"verdicts shown live {judged}")
        statuses = [e["text"] for e in ev if e["type"] == "status"]
        check(any(s.startswith("Set aside the attached “holiday.png”") for s in statuses), "status line for a set-aside file")
        done = ev[-1]
        src = {s["ref"]: s for s in done["sources"]}
        check(src[f"A{pdf['id']}"]["ok"] and src[f"A{word['id']}"]["ok"] and not src[f"A{png['id']}"]["ok"],
              f"a set-aside file is not a valid source {src}")
        check({a["name"]: a["status"] for a in done["attachments"]} ==
              {"contract.pdf": "used", "settlement.docx": "used", "holiday.png": "ignored"}, "done lists the files")
        fchat = ev[0]["chat_id"]
        msgs = c.get(f"/api/chats/{fchat}").json()["messages"]
        check([a["status"] for a in msgs[0]["attachments"]] == ["used", "used", "ignored"], "the chat shows the files")

        OPENAI["requests"].clear()
        ev = ask("ATTACH2: and the payment date?", fchat)
        req = OPENAI["requests"][0]
        hist = json.dumps(req["input"][0]["content"], ensure_ascii=False)
        check(req["input"][0]["role"] == "user" and "input_file" in hist and "input_image" not in hist and
              "was set aside (holiday photo" in hist, "later questions get the used files again, not the set-aside one")
        check(req["input"][-1]["content"] == "ATTACH2: and the payment date?", "the new question has no files")
        check("judge_attachment" not in [t.get("name") for t in req["tools"]], "nothing left to judge")

        other = up("other.pdf", pdf_raw).json()
        ask("ATTACH: one more", attachments=[other["id"]])
        n_chats = len(c.get("/api/chats").json()["chats"])
        r = c.post("/api/ask", json={"question": "steal it", "attachments": [other["id"]]})
        check(r.status_code == 400 and len(c.get("/api/chats").json()["chats"]) == n_chats,
              "a file of another chat cannot be used (and no empty chat is left)")
        check(c.post("/api/ask", json={"question": "too many", "attachments": list(range(1, 10))}).status_code == 422,
              "at most 8 files with one question")

        path = uploads.file_path(uploads.get(pdf["id"]))
        check(path.is_file() and c.delete(f"/api/chats/{fchat}").status_code == 200 and not path.exists()
              and c.get(f"/api/uploads/{pdf['id']}").status_code == 404, "deleting a chat deletes its files")
        old = up("left.pdf", pdf_raw).json()
        with store.db() as con:
            con.execute("UPDATE uploads SET created='2020-01-01T00:00:00' WHERE id=?", (old["id"],))
        check(uploads.cleanup() == 1 and uploads.get(old["id"]) is None, "files never sent are cleaned up after a day")

        # --- meaning search ---------------------------------------------------------------------------
        plan = c.get("/api/meaning/plan").json()
        check(plan["todo"] == 5 and plan["have"] == 0 and plan["cost"] >= 0, f"vector plan {plan}")
        check(c.post("/api/meaning/build").json()["started"], "build starts")
        for _ in range(100):
            time.sleep(0.1)
            if not vectors.status()["job"]["running"]:
                break
        vs = vectors.status()
        check(vs["docs"] == 5 and vs["emails"] == 0 and not vs["job"]["error"], f"vectors built {vs}")
        hits = library.search("villa finish construction contractor")
        check(hits[0]["ref"] == "D2.1" and "meaning" in hits[0]["found_by"], f"meaning search {hits[:1]}")
        check(c.get("/api/meaning/plan").json()["todo"] == 0, "nothing to redo")
        calls = OPENAI["embed_calls"]
        library.search("villa finish construction contractor")
        check(OPENAI["embed_calls"] == calls, "a repeated question is not embedded again")

        # --- a newer legal.db: only in /admin, with the system manager's own login ------------------------
        newer = TMP / "newer.db"
        make_legal_db(newer, extra_word="Pergola")
        check(c.put("/api/legal-db", content=newer.read_bytes()).status_code in (404, 405), "no upload in his app any more")
        check(c.put("/api/admin/legal-db", content=newer.read_bytes()).status_code == 401, "his login is not the admin's")
        check(bare.get("/admin").status_code == 200, "the /admin page opens (its own login form)")
        check(bare.get("/api/admin/space").status_code == 401, "admin data needs the admin login")
        check(c.post("/api/admin/login", json={"username": "Tester", "password": "pw 123!"}).status_code == 401,
              "his password does not open /admin")
        r = c.post("/api/admin/login", json={"username": " BOSS ", "password": "admin pw 9"})
        check(r.status_code == 200 and "legal_advisor_admin" in c.cookies, f"admin login {r.text}")
        sp = c.get("/api/admin/space").json()
        check({x["key"] for x in sp["rows"]} == {"legal", "app", "attached", "tmp", "other"} and sp["disk_free"] > 0
              and sp["library"]["files"] >= 1 and sp["max_mb"] == 5, f"space {sp}")
        check(c.put("/api/admin/legal-db", content=b"not a database at all, sorry").status_code == 400, "garbage refused")
        check(c.put("/api/admin/legal-db", content=gzip.compress(b"not a database either")).status_code == 400,
              "a .gz of garbage refused")
        check(bare.put("/api/admin/legal-db", content=newer.read_bytes()).status_code in (401, 403),
              "upload needs the admin login + header")
        r = c.put("/api/admin/legal-db", content=gzip.compress(newer.read_bytes()))
        check(r.status_code == 200 and r.json()["counts"]["files"] == 4, f"upload .gz {r.text}")
        check(c.get("/api/search", params={"q": "pergola"}).json()["hits"][0]["ref"] == "D2.1", "the new copy is used")
        check(c.get("/api/meaning/plan").json()["todo"] == 1, "only the changed page needs a new vector")
        r = c.put("/api/admin/legal-db", content=newer.read_bytes())
        check(r.status_code == 200 and r.json()["counts"]["files"] == 4, "a plain legal.db works too")
        check(not list((data / "tmp").glob("legal_*")) and not list(data.glob("*.unpacked")), "no upload left behind")
        c.post("/api/admin/logout")
        check(c.get("/api/admin/space").status_code == 401, "admin logged out")
        check(c.get("/api/me").status_code == 200, "his own login stays")

        # --- settings, activity, deleting, logout -----------------------------------------------------
        s = c.get("/api/settings").json()
        whats = {a["what"] for a in s["activity"]}
        check({"login failed", "login", "question", "database", "emails", "admin login",
               "admin login failed"} <= whats, f"activity {whats}")
        check("ADMIN" not in json.dumps(s) and "admin pw 9" not in json.dumps(s), "no admin setting shown to him")
        check(s["usage"]["all"]["cost"] > 0 and s["setup"]["model"] == "gpt-6-luna", "costs")
        check("sk-fake" not in json.dumps(s) and "ea_legal_fake" not in json.dumps(s), "no key is ever shown")
        check(c.delete(f"/api/chats/{chat_id}").status_code == 200 and c.get(f"/api/chats/{chat_id}").status_code == 404,
              "a chat can be deleted")
        c.post("/api/logout")
        check(c.get("/api/me").status_code == 401, "logged out")

    check(library.snippet("a " * 300 + "Verizon won " + "b " * 300, ["verizon"]).find("Verizon") > 0, "snippet")
    check(advisor.sources_of("x [D1.1, D1.2] y [E2]", {})[2]["ref"] == "E2", "several references in one bracket")
    ai_server.shutdown()
    mail_server.shutdown()
    print(f"FAKE TEST OK - {CHECKS['n']} checks, {len(OPENAI['requests'])} fake AI calls in the last part")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
