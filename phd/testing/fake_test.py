"""Tests the whole PhD Advisor with a FAKE OpenAI (run inside this test) and the real phd.db made on this PC by
Other Code\\phd_ingest.py plan (only read: it is copied into a temporary folder). No real AI, no cost.

    python testing\\fake_test.py
"""
import gzip
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
TMP = Path(tempfile.mkdtemp(prefix="phd_adv_test_"))
SOURCE_DB = next((p for p in (CODE.parent / "Other Code" / "data" / "phd_files.db",
                              CODE.parent / "Other Code" / "data" / "phd.db") if p.is_file()),
                 CODE.parent / "Other Code" / "data" / "phd_files.db")
CHECKS = {"n": 0}
OPENAI = {"requests": [], "ocr": 0, "translate": 0, "check": 0, "map": 0, "tag": 0, "voice": 0, "embed": 0,
          "cards": 0, "again": 0}


def check(cond, what):
    CHECKS["n"] += 1
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        raise AssertionError(f"FAILED: {what}")


# ============================================================================================
# Fake OpenAI (Responses API: the advisor streams; reading / translating / checking a paper does not)
# ============================================================================================
class FakeOpenAI(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, data):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw)

    def _events(self, events):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for e in events:
            self.wfile.write(("data: " + json.dumps(e) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.endswith("/embeddings"):
            OPENAI["embed"] += 1
            vecs = []
            for t in body["input"]:
                v = [0.0] * body.get("dimensions", 1024)
                for w in re.findall(r"\w+", t.lower()):
                    v[hash(w) % len(v)] += 1.0
                vecs.append(v)
            return self._json(200, {"data": [{"index": i, "embedding": v} for i, v in enumerate(vecs)],
                                    "usage": {"total_tokens": 10 * len(vecs)}})
        OPENAI["requests"].append(body)
        usage = {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 200}
        if not body.get("stream"):
            text = self._answer_plain(body)
            return self._json(200, {"status": "completed", "usage": usage, "output": [
                {"type": "message", "content": [{"type": "output_text", "text": text}]}]})
        items = body["input"]
        outputs = [i for i in items if isinstance(i, dict) and i.get("type") == "function_call_output"]
        done = {"type": "response.completed", "response": {"usage": usage}}

        def call(name, args, n):
            item = {"type": "function_call", "id": f"fc{n}", "call_id": f"c{n}", "name": name,
                    "arguments": json.dumps(args), "status": "completed"}
            return [{"type": "response.output_item.done", "item": item}]

        if not outputs:
            return self._events(call("search_documents", {"query": "quokka reputation", "folder": None, "limit": None}, 0)
                                + [done])
        if len(outputs) == 1:
            hits = json.loads(outputs[0]["output"])["hits"]
            return self._events(call("read_document", {"file_id": hits[0]["file_id"], "parts": [hits[0]["part"]]}, 1)
                                + [done])
        hits = json.loads(outputs[0]["output"])["hits"]
        text = "His papers say this [" + hits[0]["ref"] + "]" + "".join(f"[{h['ref']}]" for h in hits[1:2]) + " [D99999.9]."
        return self._events([{"type": "response.output_text.delta", "delta": text},
                             {"type": "response.output_item.done", "item": {"type": "message", "content": [
                                 {"type": "output_text", "text": text, "annotations": []}]}}, done])

    def _answer_plain(self, body):
        inp = body["input"]
        if isinstance(inp, str) and "Give the book's details" in inp:          # book cards (bookcards.py)
            OPENAI["cards"] += 1
            return json.dumps({"title": "سمعة الدول", "subtitle": None, "authors": ["Simon Anholt"], "translator": None,
                               "editor": None, "publisher": "Test Press", "place": "London", "year": "2010",
                               "edition": None, "isbn": None, "language": "English",
                               "title_english": "The Reputation of Nations"})
        if isinstance(inp, str) and "This is part " in inp and "key_points" in inp:
            OPENAI["cards"] += 1
            pages = [int(x) for x in re.findall(r"^\[page (\d+)\]", inp, re.M)]
            target = int(re.search(r"LENGTH: (\d+) words", inp).group(1))
            again = "Your last summary" in inp
            OPENAI["again"] += again
            short = not again and pages[0] == 1                              # the first part: too short at first
            points = [{"point": "A made-up point", "quote": "this sentence is not in the book at all", "page": pages[0]}]
            if 4 in pages:                                                   # the right quote, the wrong page
                points.append({"point": "Reputation is an asset", "quote": "Reputation is a strategic asset of the nation",
                               "page": pages[-1]})
            return json.dumps({"summary": " ".join(["word"] * (max(1, target // 4) if short else target)),
                               "related": [{"idea": "Defending a country's reputation", "why": "for defending",
                                            "pages": [pages[0], 9999]}],
                               "key_points": points, "terms": ["reputation", "nation"]})
        if isinstance(inp, str) and "KNOWLEDGE CARD" in inp:
            OPENAI["cards"] += 1
            two = ["one", "two"]
            return json.dumps({
                "central_idea": "Reputation is protected in every field",
                "ten_key_ideas": [{"idea": f"Idea {i}", "pages": [4]} for i in range(1, 11)],
                "school_and_field": "nation branding", "complete_or_summarized": "complete",
                "phd_fit": {"defending": "answering reports", "marketing": "investors", "fields": "economy",
                            "inside_outside": "both"},
                "know_by_heart": [{"idea": "Reputation is protected in every field", "why": "his PhD frame",
                                   "pages": [4, 999]}],
                "strengths": two, "weaknesses": two, "limits": two, "overtaken_by_time": two,
                "strongest_opposing_argument": "x", "compare_with_ansana": "x",
                "applications": {k: "x" for k in ("political", "economic", "managerial", "investment", "religious", "human")},
                "five_questions": two, "five_titles": two, "three_post_ideas": two, "three_proposed_quotations": two,
                "practical_application": "x", "knowledge_comparison": "x", "research_question": "x",
                "keywords": two, "classification": ["national reputation and media"], "what_it_adds": "x",
                "reconsider": "x", "value": "x"})
        if isinstance(inp, str) and "reading map" in inp:
            OPENAI["map"] += 1
            refs = re.findall(r"<<<(D\d+\.\d+) \|", inp)
            return json.dumps({"items": [{"ref": r, "summary": f"Summary of {r}: reputation and nation branding"
                                          if i % 2 == 0 else f"Summary of {r}: research methods",
                                          "keywords": ["reputation", "سمعة"]} for i, r in enumerate(refs)]})
        if isinstance(inp, str) and "theme tree (version" in inp:
            OPENAI["tag"] += 1
            refs = re.findall(r"^- (D\d+\.\d+) ", inp, re.M)
            return json.dumps({"items": [{"ref": r, "themes": ["2"] if i % 2 == 0 else ["4", "99"]}
                                         for i, r in enumerate(refs)]})
        if isinstance(inp, str) and "STYLE PROFILE" in inp:
            OPENAI["voice"] += 1
            return "## Voice\nCalm, warm, humanising (أنسنة). Short sentences."
        if isinstance(inp, list):  # a page picture: OCR
            OPENAI["ocr"] += 1
            prompt = inp[0]["content"][0]["text"]
            assert inp[0]["content"][1]["type"] == "input_image"
            n = OPENAI["ocr"]
            if "=== ENGLISH ===" in prompt:
                return (f"=== LANGUAGE ===\nArabic\n=== TEXT ===\nسمعة الدولة quokka{n}\n=== ENGLISH ===\n"
                        f"The reputation of the state quokka{n}")
            return f"=== LANGUAGE ===\nArabic\n=== TEXT ===\nكتاب عن سمعة الدولة wombat{n}"
        if "Translate this text" in inp:
            OPENAI["translate"] += 1
            return "<<<TEXT\nEnglish translation of the Arabic part.\nTEXT>>>"
        if "RELATED" in inp:
            OPENAI["check"] += 1
            sample = inp.split("<<<")[-1].lower()
            return "NOT RELATED: a cake recipe" if "cake" in sample else "RELATED: research material on reputation"
        return "?"


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def wait_paper(c, file_id, secs=40):
    for _ in range(secs * 10):
        docs = c.get("/api/papers").json()["documents"]
        d = next((x for x in docs if x["id"] == file_id), None)
        if d and d["status"] != "reading":
            return d
        time.sleep(0.1)
    return d


# ============================================================================================
def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not SOURCE_DB.is_file():
        sys.exit(f"Make phd.db first (free, no AI):  python \"{CODE.parent / 'Other Code' / 'phd_ingest.py'}\" plan")
    ai_server = serve(FakeOpenAI)
    data = TMP / "data"
    os.environ.update({
        "DATA_DIR": str(data), "INGEST_DB": str(SOURCE_DB), "OPENAI_API_KEY": "sk-fake",
        "OPENAI_BASE_URL": f"http://127.0.0.1:{ai_server.server_port}/v1", "OPENAI_MODEL": "gpt-6-luna",
        "WEB_SEARCH": "false", "MAX_TOOL_ROUNDS": "3", "APP_USERNAME": "Tester", "APP_PASSWORD": "pw 123!",
        "SECRET_KEY": "test-secret", "ADMIN_USERNAME": "boss", "ADMIN_PASSWORD": "admin pw", "OPEN_BROWSER": "false",
        "LOGIN_MAX_WRONG": "50", "OCR_THREADS": "2"})
    sys.path.insert(0, str(CODE))
    import config

    config.BUNDLED_DB = TMP / "no-bundled.db"  # never a copy next to the code
    import app as web
    import library
    import papers
    from fastapi.testclient import TestClient

    check(str(config.PHD_DB).startswith(str(TMP)), "the test uses its own folder")
    before = SOURCE_DB.stat().st_mtime_ns
    counts = library.copy_db(SOURCE_DB)
    check(counts["files"] >= 20 and counts["parts"] > 100, f"copy-db from the real phd.db {counts}")
    check(SOURCE_DB.stat().st_mtime_ns == before, "the real phd.db is only read")

    with TestClient(web.app) as c:
        H = {"x-requested-with": "phd-advisor"}
        check(c.get("/api/me").status_code == 401, "login needed")
        check(c.post("/api/login", json={"username": "Tester", "password": "pw 123!"}, headers=H).status_code == 200, "login")
        me = c.get("/api/me").json()
        check(me["library"]["files"] == counts["files"], "the app sees the PhD files")
        folders = [f["folder"] for f in c.get("/api/library").json()["folders"]]
        check("PhD files" in folders, f"Library folder {folders}")
        hits = c.get("/api/search", params={"q": "reputation"}).json()["hits"]
        check(hits and hits[0]["ref"].startswith("D") and hits[0]["file"].startswith("PhD files/"), "search his PhD files")
        p = c.get(f"/api/parts/{hits[0]['file_id']}/{hits[0]['part']}").json()
        check(p["text"] and p["file"].startswith("PhD files/"), "page viewer")
        orig = c.get(f"/api/original/{hits[0]['file_id']}")
        check(orig.status_code == 200 and orig.content[:2] == b"PK", "open the original Word file (from this PC)")
        check("phd-advisor" in c.get("/static/app.js").text and "Emails" not in c.get("/").text, "the PhD page, no emails")
        js = c.get("/static/app.js")
        again = c.get("/static/app.js", headers={"If-None-Match": js.headers.get("etag", "")})
        check(js.headers.get("cache-control") == "no-cache" and again.status_code == 304,
              "app.js is re-checked on every load (a deploy shows at once, 304 when unchanged)")

        # --- uploads ---------------------------------------------------------------------------------------
        import pymupdf
        from PIL import Image

        def picture(seed, n=600):
            import random
            rnd = random.Random(seed)
            img = Image.frombytes("RGB", (n, n), bytes(rnd.getrandbits(8) for _ in range(n * n * 3)))
            b = io.BytesIO()
            img.save(b, "PNG")
            return b.getvalue()

        doc = pymupdf.open()
        doc.new_page().insert_text((72, 72), "Nation branding and public diplomacy: how a country protects its image abroad. " * 3)
        page = doc.new_page()
        page.insert_image(page.rect, stream=picture(1))
        pdf = doc.tobytes()

        def up(raw, name, collection="PhD files", folder=""):
            return c.post("/api/papers", content=raw, headers={**H, "X-File-Name": quote(name),
                                                               "X-Collection": quote(collection), "X-Folder": quote(folder)})

        check(up(b"%PDF x", "passport scan.pdf").status_code == 400, "an ID file is refused by its name")
        check(up(b"MZ", "tool.exe").status_code == 400, "a program is refused")
        check(c.post("/api/papers", content=pdf, headers={"X-File-Name": "x.pdf"}).status_code == 403, "app header needed")
        r = up(pdf, "Chapter 2 draft.pdf", "PhD files", "Chapter 2")
        info = r.json()
        check(r.status_code == 200 and info["id"] > 100000 and info["folder"] == "PhD files/Uploaded/Chapter 2",
              f"uploaded: {info.get('ref')} in {info.get('folder')}")
        d = wait_paper(c, info["id"])
        check(d["status"] == "done" and d["read"] == 2 and OPENAI["ocr"] == 1 and d["related"] is True,
              f"read: text page by code, the scan by OCR, checked as research ({d})")
        check(c.post("/api/papers", content=pdf, headers={**H, "X-File-Name": "again.pdf"}).json()["duplicate"],
              "the same file again: the one already there")
        found = c.get("/api/search", params={"q": "quokka1"}).json()["hits"]
        check(found and found[0]["file_id"] == info["id"], "the OCR text is searchable at once")
        found = c.get("/api/search", params={"q": "nation branding"}).json()["hits"]
        check(any(h["file_id"] == info["id"] for h in found), "the PDF's own text is searchable")
        p2 = c.get(f"/api/parts/{info['id']}/2").json()
        check("quokka1" in p2["english"] and "سمعة" in p2["text"], "page viewer: the scan's Arabic + English")
        o2 = c.get(f"/api/original/{info['id']}")
        check(o2.status_code == 200 and o2.content == pdf and "Chapter%202%20draft.pdf" in o2.headers["content-disposition"],
              "open the uploaded original")
        folders = [f["folder"] for f in c.get("/api/library").json()["folders"]]
        check("PhD files/Uploaded/Chapter 2" in folders, "its folder in the Library")
        files = c.get("/api/library/files", params={"folder": "PhD files/Uploaded/Chapter 2"}).json()["files"]
        check(files and files[0]["id"] == info["id"], "and the file in it")

        # an Arabic Word file: translated (PhD files get English)
        from docx import Document
        w = Document()
        w.add_paragraph("الفصل الثاني: حماية سمعة الدولة في مواجهة الأزمات الإعلامية وإدارة الاتصال الاستراتيجي داخليا وخارجيا. " * 3)
        b = io.BytesIO()
        w.save(b)
        r = up(b.getvalue(), "الفصل الثاني.docx")
        d = wait_paper(c, r.json()["id"])
        check(d["status"] == "done" and OPENAI["translate"] >= 1, "Arabic Word file: text by code + English translation")
        # a book page (picture): OCR, no English
        ocr_before = OPENAI["ocr"]
        r = up(picture(2), "book page 14.png", "Books", "Nation Brands")
        d = wait_paper(c, r.json()["id"])
        last_ocr = [q for q in OPENAI["requests"] if isinstance(q.get("input"), list)][-1]
        check(d["status"] == "done" and OPENAI["ocr"] == ocr_before + 1
              and "=== ENGLISH ===" not in last_ocr["input"][0]["content"][0]["text"], "a book page: OCR without English")
        bp = c.get(f"/api/parts/{d['id']}/1").json()
        check("wombat" in bp["text"] and bp["english"] == bp["text"], "the book page keeps its own language")
        check(d["folder"] == "Books/Uploaded/Nation Brands", "books go under Books")

        # a wrong file: set aside until he keeps it
        r = up(b"Grandma's chocolate cake recipe: butter, eggs, sugar, cocoa. Bake 30 minutes at 180 C.", "cake.txt")
        cake = wait_paper(c, r.json()["id"])
        check(cake["related"] is False and "recipe" in cake["reason"] and cake["file_status"] == "aside",
              f"a wrong file: not related -> set aside ({cake['reason']})")
        check(not [h for h in c.get("/api/search", params={"q": "chocolate cake"}).json()["hits"]
                   if h["file_id"] == cake["id"]], "set aside: not in search")
        check(c.post(f"/api/papers/{cake['id']}/keep", headers=H).json()["kept"], "Keep it")
        check([h for h in c.get("/api/search", params={"q": "chocolate cake"}).json()["hits"] if h["file_id"] == cake["id"]],
              "kept: now it is found")
        check(c.delete(f"/api/papers/{cake['id']}", headers=H).status_code == 200
              and not (config.PAPER_FILES / f"{cake['id']}.txt").exists(), "removed (and its file)")
        check(c.delete(f"/api/papers/{hits[0]['file_id']}", headers=H).status_code == 400,
              "the PC's PhD files cannot be removed here")

        # --- asking: the AI searches both databases and cites -------------------------------------------------
        OPENAI["requests"].clear()
        r = c.post("/api/ask", json={"question": "What do my papers say about reputation?", "web": False}, headers=H)
        events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
        done = events[-1]
        check(done["type"] == "done", f"answered: {[e.get('text') for e in events if e['type'] == 'status']}")
        names = [t.get("name") or t.get("type") for t in OPENAI["requests"][0]["tools"]]
        check(names == ["search_documents", "read_document", "list_documents", "library_map", "themes", "save_themes",
                        "restore_themes", "theme_pages", "start_job", "save_work", "my_work", "book_cards",
                        "read_attachment", "his_voice", "related_papers"],
              f"tools {names}")
        check("PhD brain" in OPENAI["requests"][0]["instructions"] and "Ansana" in OPENAI["requests"][0]["instructions"],
              "the PhD prompt")
        src = {s["ref"]: s for s in done["sources"]}
        good = [s for s in done["sources"] if s["ok"]]
        check(good and good[0]["name"] and not src["D99999.9"]["ok"], f"citations resolved, a made-up one marked {done['sources']}")
        check(any(s["ref"].startswith(f"D{info['id']}.") for s in good), "an uploaded paper cited like the others")

        # --- /admin: replace a whole database (.gz), download everything (.zip) -----------------------------------
        gz = TMP / "phd_files_full.db.gz"
        with open(SOURCE_DB, "rb") as fin, gzip.open(gz, "wb") as fout:
            shutil.copyfileobj(fin, fout)
        check(c.put("/api/admin/db/phd_files?mode=whole", content=gz.read_bytes(), headers=H).status_code == 401,
              "only the system manager uploads databases")
        c.post("/api/admin/login", json={"username": "boss", "password": "admin pw"}, headers=H)
        r = c.put("/api/admin/db/phd_files?mode=whole", content=gz.read_bytes(), headers=H)
        check(r.status_code == 200 and r.json()["counts"]["files"] == counts["files"], "Replace whole (phd_files) in /admin")
        check(c.get("/api/search", params={"q": "quokka1"}).json()["hits"], "the uploaded papers stay")
        check(c.put("/api/admin/db/books?mode=new", content=b"junk", headers=H).status_code == 400, "a wrong file is refused")
        r = c.get("/api/admin/download")
        import zipfile
        z = zipfile.ZipFile(io.BytesIO(r.content))
        check(r.status_code == 200 and {"phd_files.db", "uploads.db", "manifest.json"} <= set(z.namelist()),
              f"/admin download: one .zip {z.namelist()}")
        dbs = {d["key"]: d for d in c.get("/api/admin/databases").json()["databases"]}
        check(dbs["phd_files"]["files"] == counts["files"] and set(dbs) == {"phd_files", "books", "newspaper", "x_posts",
                                                                           "instagram"}, "five database rows")
        c.post("/api/admin/logout", headers=H)

        # --- restart in the middle of a reading: it goes on ------------------------------------------------------
        with papers.db() as con:
            con.execute("UPDATE parts SET status='todo', english=NULL WHERE file_id=? AND no=2", (info["id"],))
            con.execute("UPDATE uploads_meta SET job='reading' WHERE file_id=?", (info["id"],))
        n = papers.resume()
        d = wait_paper(c, info["id"])
        check(n == 1 and d["status"] == "done" and d["waiting"] == 0, "a half-read paper is finished after a restart")

        # --- themes built with him: map, versions, tagging, links, voice, lectures ------------------------------
        import themes

        def wait_job(name, secs=60):
            for _ in range(secs * 10):
                j = c.get("/api/themes").json()["jobs"][name]
                if not j["running"]:
                    return j
                time.sleep(0.1)
            return j

        ov = c.get("/api/themes").json()
        check(ov["version"] == 1 and [n["name"] for n in ov["tree"]][:3] == ["Humanising (Ansana)",
              "Defending a country's reputation", "Nation branding"], "version 1: the starting themes from his aims")
        plan = c.get("/api/jobs/tag/plan").json()
        check("map first" in plan["note"].lower(), "tagging asks for the map first")
        plan = c.get("/api/jobs/map/plan").json()
        check(plan["todo"] >= 100 and plan["cost"] > 0, f"map plan: {plan['todo']} parts, ${plan['cost']}")
        check(c.post("/api/jobs/map/start", headers=H).json()["started"], "map started")
        j = wait_job("map")
        mapped = c.get("/api/themes").json()["map_parts"]
        check(not j["error"] and mapped == plan["todo"] and OPENAI["map"] >= 2, f"map built: {mapped} parts ({j})")
        check(c.get("/api/jobs/map/plan").json()["todo"] == 0, "map: nothing left (only new parts next time)")
        import advisor
        looked = {}
        out, status = advisor.run_tool("library_map", {"source": "phd_files", "offset": None}, looked)
        check('"items"' in out and looked, "the AI reads the map")
        tree = [{"id": "1", "name": "Ansana", "name_ar": "أنسنة", "about": "his idea", "children": []},
                {"id": "2", "name": "Reputation defence", "children": [{"id": "2.1", "name": "Crisis communication"}]},
                {"id": "4", "name": "Methods", "children": []}]
        out, status = advisor.run_tool("save_themes", {"tree_json": json.dumps(tree), "note": "merged 1 and 2"}, looked)
        check('"version": 2' in out and "version 2" in status, "save_themes -> version 2")
        out, _ = advisor.run_tool("save_themes", {"tree_json": '[{"id": "1", "name": "A"}, {"id": "1", "name": "B"}]',
                                                  "note": "x"}, looked)
        check("used twice" in out, "a bad tree is refused with the reason")
        out, _ = advisor.run_tool("start_job", {"job": "tag", "confirm": False}, looked)
        check('"started": false' in out and "Ask him" in out, "start_job without confirm only gives the cost")
        out, _ = advisor.run_tool("start_job", {"job": "tag", "confirm": True}, looked)
        j = wait_job("tag")
        ov = c.get("/api/themes").json()
        top = {n["id"]: n["parts"] for n in ov["tree"]}
        check(not j["error"] and ov["tagged_parts"] == mapped and top["2"] > 0 and top["4"] > 0 and "99" not in top,
              f"tagged with version 2: {top} (an unknown theme id is dropped)")
        pages = c.get("/api/themes/2/pages").json()["pages"]
        check(pages and pages[0]["ref"].startswith("D"), "the pages of a theme")
        r = c.post("/api/themes/restore/1", headers=H).json()
        check(r["version"] == 3 and c.get("/api/themes").json()["tree"][0]["name"] == "Humanising (Ansana)",
              "bring back version 1 (as version 3); older versions stay")
        check(len(c.get("/api/themes").json()["versions"]) == 3, "three versions in the list")
        # his X posts arrive (a new part from the PC): the map only reads them, then links + voice
        import sqlite3
        delta = TMP / "x_new.db"
        dc = sqlite3.connect(delta)
        dc.executescript("""CREATE TABLE files(id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, folder TEXT, name TEXT,
          ext TEXT, size INTEGER, mtime REAL, status TEXT, note TEXT, languages TEXT, parts INTEGER, cost REAL,
          updated TEXT, sha256 TEXT, url TEXT, published TEXT);
          CREATE TABLE parts(file_id INTEGER, no INTEGER, label TEXT, method TEXT, why TEXT, src TEXT, hash TEXT,
          language TEXT, text TEXT, english TEXT, model TEXT, tokens_in INTEGER, tokens_out INTEGER, cost REAL,
          status TEXT, error TEXT, updated TEXT, PRIMARY KEY(file_id, no));
          CREATE TABLE removed(path TEXT PRIMARY KEY); CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
          INSERT INTO meta VALUES('source','x_posts'),('kind','new');""")
        for k in range(3):
            fid = 400001 + k
            dc.execute("INSERT INTO files(id, path, folder, name, status, url, published) VALUES(?,?,?,?,?,?,?)",
                       (fid, f"X posts\\2026-11\\{fid}", "X posts\\2026-11", f"post {k}", "done",
                        f"https://x.com/azizalabdulatef/status/{fid}", "2026-11-2" + str(k)))
            dc.execute("INSERT INTO parts(file_id, no, label, method, language, text, english, status) "
                       "VALUES(?,1,'post','text','Arabic',?,?,'done')",
                       (fid, f"سمعة الدولة والأنسنة منشور {k} reputation", f"Reputation of the state, post {k}"))
        dc.commit()
        dc.close()
        merged = library.merge_new("x_posts", delta)
        check(merged["added"] == 3, f"his X posts merged as a new part {merged}")
        check(c.get("/api/jobs/map/plan").json()["todo"] == 3, "the map: only the 3 new posts to do")
        c.post("/api/jobs/map/start", headers=H)
        wait_job("map")
        p_x = c.get("/api/parts/400001/1").json()
        check(p_x["url"].startswith("https://x.com/"), "an X post shows where it was published")
        check(c.post("/api/jobs/links/start", headers=H).json()["started"], "links started")
        j = wait_job("links")
        check(not j["error"] and OPENAI["embed"] >= 1 and "links from 3" in j["note"], f"links job ran ({j['note']})")
        rel = c.get("/api/related/D400001.1").json()["related"]
        check(rel and rel[0]["ref"].startswith("D") and int(rel[0]["ref"][1:].split(".")[0]) < 400001,
              f"an X post is linked to PhD pages: {rel[:1]}")
        out, _ = advisor.run_tool("related_papers", {"ref": "D400001"}, looked)
        check('"related": [{' in out, "related_papers for a whole post")
        check(c.post("/api/jobs/voice/start", headers=H).json()["started"], "voice started")
        j = wait_job("voice")
        v = c.get("/api/voice").json()
        check(not j["error"] and "أنسنة" in v["profile"] and OPENAI["voice"] == 1, "his style profile made")
        out, _ = advisor.run_tool("his_voice", {"kind": "x", "limit": 2}, looked)
        check("profile" in out and "سمعة الدولة" in out, "his_voice: profile + his own posts (original Arabic)")
        # --- his own guide (Themes page): with every question, and first for his voice ---------------------------
        ins = advisor.instructions(False)
        check("DEFENDING - when someone attacks" in ins and "MARKETING - when the country" in ins
              and "social media" in ins and "regionally and internationally" in ins, "his PhD foundation (12 Dec)")
        check("BOOK CARD" in ins and "# His own guide" not in ins, "the book-card rule; no guide yet")
        check(c.put("/api/guide", content=b"x" * 300, headers={**H, "x-file-name": "guide.exe"}).status_code == 400,
              "guide: a wrong file type is refused")
        check(c.put("/api/guide", content=b"too short", headers={**H, "x-file-name": "g.txt"}).status_code == 400,
              "guide: a file with almost no text is refused")
        check(c.put("/api/guide", content=b"x" * 300, headers={"x-file-name": "g.txt"}).status_code == 403,
              "guide: a change needs the app header")
        import pymupdf
        doc = pymupdf.open()
        for i in range(1, 4):
            pg = doc.new_page()
            pg.insert_text((72, 40), f"DR. AZIZ AI | FOUNDATIONAL VERSION 3.0 {i}")
            for k in range(4):
                pg.insert_text((72, 100 + 20 * k), f"Section {i}.{k}: " + ["love is the method", "reason is the tool",
                               "ethics guide it", "dignity is the purpose"][k] + [" in politics", " in the economy", " in religion"][i - 1])
        pdf = doc.tobytes()
        doc.close()
        r = c.put("/api/guide", content=pdf, headers={**H, "x-file-name": quote("دليل Dr Aziz.pdf")})
        g = r.json()
        check(r.status_code == 200 and g["guide"]["name"] == "دليل Dr Aziz.pdf" and "Section 3.3" in g["text"]
              and "FOUNDATIONAL VERSION" not in g["text"], "guide: a PDF is read, its running header taken out")
        ins = advisor.instructions(False)
        check("# His own guide" in ins and "Section 2.1" in ins and ins.index("# His own guide") > ins.index("# How you answer"),
              "guide: in the instructions of every question, after the app's own rules")
        out, _ = advisor.run_tool("his_voice", {"kind": "x", "limit": 1}, looked)
        check("comes FIRST" in out and "Section" not in out, "his_voice points to his guide (not sent twice)")
        check(c.post("/api/jobs/voice/start", headers=H).json()["started"], "voice started again")
        j = wait_job("voice")
        last = [q for q in OPENAI["requests"] if "STYLE PROFILE" in str(q.get("input"))][-1]["input"]
        check(not j["error"] and "<<<HIS GUIDE" in last and "Section 1.0" in last, "the voice profile is made with his guide")
        txt = ("I write to breathe: one idea, a paradox, a memorable ending. " * 8).encode()
        g2 = c.put("/api/guide", content=txt, headers={**H, "x-file-name": "v2.txt"}).json()
        check(g2["guide"]["name"] == "v2.txt" and len(g2["versions"]) == 2, "guide: a new version is used, the old one kept")
        off = c.post("/api/guide/off", headers=H).json()
        check(off["guide"] is None and "# His own guide" not in advisor.instructions(False), "guide: turned off")
        back = c.post(f"/api/guide/use/{g['guide']['id']}", headers=H).json()
        check(back["guide"]["name"] == "دليل Dr Aziz.pdf" and "Section 1.2" in advisor.instructions(False),
              "guide: an earlier version used again")
        check(c.post("/api/guide/use/99999", headers=H).status_code == 400, "guide: an unknown version is refused")
        out, _ = advisor.run_tool("save_lecture", {"title": "Reputation in a crisis", "audience": "diplomatic academy",
                                                   "minutes": 45, "language": "English",
                                                   "outline": "## Goals\n- one [D1.1]", "theme_id": "2"}, looked)
        lid = json.loads(out)["lecture_id"]
        lst = c.get("/api/lectures").json()["lectures"]
        check(lst and lst[0]["title"] == "Reputation in a crisis", "saved lecture is listed")
        dl = c.get(f"/api/lectures/{lid}/download")
        check(dl.status_code == 200 and "# Reputation in a crisis" in dl.text and "attachment" in dl.headers["content-disposition"],
              "download the lecture (.md)")
        check(c.delete(f"/api/lectures/{lid}", headers=H).status_code == 200 and not c.get("/api/lectures").json()["lectures"],
              "delete the lecture")

        # --- his work: save_work with slides -> Word / PowerPoint / Markdown; my_work --------------------------
        from docx import Document as _Doc
        from pptx import Presentation as _Deck
        slides = [{"title": "Why reputation matters", "bullets": ["Trust [D1.1]", "Investment"], "notes": "Start with a story."},
                  {"title": "Defending vs marketing", "bullets": ["Two different ways"], "notes": "Never mix them."}]
        out, _ = advisor.run_tool("save_work", {
            "kind": "lecture", "title": "Reputation in a crisis", "audience": "diplomatic academy", "minutes": 45,
            "language": "English", "content": "## Goals\n- one [D1.1]\n\n## Cases\n| Case | Way |\n|---|---|\n| Report | defending |",
            "slides_json": json.dumps(slides), "theme_id": None, "work_id": None}, looked)
        wid = json.loads(out)["work_id"]
        lst = c.get("/api/lectures").json()["lectures"]
        check(lst[0]["id"] == wid and lst[0]["kind"] == "lecture" and lst[0]["has_slides"], "save_work: a lecture with slides")
        dx = c.get(f"/api/lectures/{wid}/download", params={"fmt": "docx"})
        wd = _Doc(io.BytesIO(dx.content))
        texts = [p.text for p in wd.paragraphs]
        check(dx.status_code == 200 and "Reputation in a crisis" in texts and "Speaker notes: Never mix them." in texts
              and wd.tables and wd.tables[0].cell(1, 1).text == "defending", "download as Word: headings, table, slides + notes")
        px = c.get(f"/api/lectures/{wid}/download", params={"fmt": "pptx"})
        deck = _Deck(io.BytesIO(px.content))
        check(px.status_code == 200 and len(deck.slides) == 3 and deck.slides[1].shapes.title.text == "Why reputation matters"
              and deck.slides[2].notes_slide.notes_text_frame.text == "Never mix them.",
              "download as PowerPoint: a title slide + 2 slides with speaker notes")
        out, _ = advisor.run_tool("save_work", {
            "kind": "research", "title": "سمعة الدولة في الأزمات", "audience": "", "minutes": None, "language": "Arabic",
            "content": "## النتائج\n- الدفاع عن السمعة [D1.1]", "slides_json": None, "theme_id": None, "work_id": None}, looked)
        rid = json.loads(out)["work_id"]
        ar = _Doc(io.BytesIO(c.get(f"/api/lectures/{rid}/download", params={"fmt": "docx"}).content))
        bidi = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}bidi"
        check(any(p._p.pPr is not None and p._p.pPr.find(bidi) is not None for p in ar.paragraphs),
              "an Arabic work is right to left in Word")
        mine = json.loads(advisor.run_tool("my_work", {"work_id": None}, looked)[0])["work"]
        check({w["kind"] for w in mine} == {"lecture", "research"}, "my_work lists his work")
        out, _ = advisor.run_tool("save_work", {
            "kind": "lecture", "title": "Reputation in a crisis (v2)", "audience": "", "minutes": 60, "language": "English",
            "content": "## New", "slides_json": None, "theme_id": None, "work_id": wid}, looked)
        w2 = json.loads(advisor.run_tool("my_work", {"work_id": wid}, looked)[0])
        check(json.loads(out)["work_id"] == wid and w2["title"].endswith("(v2)") and w2["minutes"] == 60
              and len(c.get("/api/lectures").json()["lectures"]) == 2, "save_work with work_id replaces it")
        bad = json.loads(advisor.run_tool("save_work", {
            "kind": "lecture", "title": "x", "audience": "", "minutes": 1, "language": "", "content": "x",
            "slides_json": "not json", "theme_id": None, "work_id": None}, looked)[0])
        check("JSON" in bad.get("error", ""), "bad slides are refused with the reason")
        mdl = c.get(f"/api/lectures/{rid}/download")
        check(mdl.status_code == 200 and mdl.text.startswith("# سمعة الدولة في الأزمات") and "Research brief" in mdl.text,
              "download as Markdown")
        for x in (wid, rid):
            c.delete(f"/api/lectures/{x}", headers=H)

        # --- 🔬 Research mode -----------------------------------------------------------------------------------
        OPENAI["requests"].clear()
        r = c.post("/api/ask", json={"question": "How do states answer reports?", "web": False, "mode": "research"},
                   headers=H)
        ev = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
        sent = OPENAI["requests"][0]["input"][-1]["content"]
        steps = [e["text"] for e in ev if e["type"] == "status"]
        check(ev[-1]["type"] == "done" and steps[0].startswith("🔬 Research mode") and isinstance(sent, str)
              and sent.startswith("How do states answer reports?") and "Research mode: he wants a thorough" in sent,
              "🔬 Research: the AI gets the research steps")
        import store as _store
        first = _store.messages(ev[0]["chat_id"])[0]
        check(first["content"] == "How do states answer reports?" and first["meta"].get("mode") == "research",
              "the question is kept as he asked it, marked research")

        # --- attachments: PowerPoint, Excel, PDF text, scans, long files read in parts ------------------------------
        import uploads

        def attach(raw, name):
            return c.post("/api/uploads", content=raw, headers={**H, "X-File-Name": quote(name)})

        prs = _Deck()
        sl = prs.slides.add_slide(prs.slide_layouts[1])
        sl.shapes.title.text = "Nation branding"
        sl.placeholders[1].text = "Soft power quokkaslide"
        b = io.BytesIO()
        prs.save(b)
        a1 = attach(b.getvalue(), "slides.pptx").json()
        check(a1["kind"] == "slides" and "=== Slide 1 ===" in uploads.get(a1["id"])["text"]
              and "quokkaslide" in uploads.get(a1["id"])["text"], "a PowerPoint attachment is read as text")
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active.append(["Country", "Score"])
        wb.active.append(["UAE", 82])
        xb = io.BytesIO()
        wb.save(xb)
        a2 = attach(xb.getvalue(), "scores.xlsx").json()
        check(a2["kind"] == "sheet" and "UAE | 82" in uploads.get(a2["id"])["text"], "an Excel attachment is read as text")
        tdoc = pymupdf.open()
        for i in range(1, 4):
            tp = tdoc.new_page()
            for k in range(6):
                tp.insert_text((72, 80 + 18 * k), f"Chapter {i}: public diplomacy and a state's reputation wallaby{i}.")
        a4 = attach(tdoc.tobytes(), "chapter.pdf").json()
        p4 = uploads.parts(uploads.get(a4["id"]))
        check(p4[1]["type"] == "input_text" and "[page 2]" in p4[1]["text"] and "wallaby2" in p4[1]["text"],
              "a PDF with text goes as its text, page by page")
        sdoc = pymupdf.open()
        sp = sdoc.new_page()
        sp.insert_image(sp.rect, stream=picture(3))
        a3 = attach(sdoc.tobytes(), "scan.pdf").json()
        check(uploads.parts(uploads.get(a3["id"]))[1]["type"] == "input_file", "a scanned PDF goes as it is")
        a5 = attach(("Reputation paragraph. " * 3000 + " kangaroo-needle " + "More text. " * 3000).encode(), "long notes.txt").json()
        u5 = uploads.get(a5["id"])
        n5 = uploads.parts_of(u5["text"])
        first_part = uploads.parts(u5)[1]["text"]
        check(n5 >= 2 and f"part 1 of {n5}" in first_part and "kangaroo" not in first_part,
              "a long file: part 1 goes with the question, the label says how many parts")
        files5 = {"id": 0, "files": {a5["id"]: dict(u5, status="used")}}
        found = json.loads(advisor.run_tool("read_attachment", {"attachment_id": a5["id"], "part": None,
                                                                 "find": "kangaroo needle"}, looked, files5)[0])
        check(found["found"] and "kangaroo" in found["found"][0]["text"], "read_attachment finds words in it")
        part = json.loads(advisor.run_tool("read_attachment", {"attachment_id": a5["id"], "part": found["found"][0]["part"],
                                                                "find": None}, looked, files5)[0])
        check("kangaroo-needle" in part["text"] and part["parts"] == n5, "read_attachment reads that part")
        check(attach(b"PK..", "broken.pptx").status_code == 400, "a broken PowerPoint is refused")

        # --- book cards, made here by the (fake) AI ---------------------------------------------------------------
        import bookcards
        config.BOOK_CARD_CHUNK_WORDS = 120
        pages = []
        for n in range(1, 13):
            text = f"Chapter text of page {n}: the reputation of a state is protected in the economy and in security. " * 3
            if n == 4:
                text += "Reputation is a strategic asset of the nation. "
            pages.append(f"========= page : {n} ==========\n{text}\n{n - 2 if n > 2 else ''}\n")
        r = up("".join(pages).encode(), "book2.txt", "Books", "Scans")
        bk = wait_paper(c, r.json()["id"])
        check(bk["status"] == "done", "a book's text uploaded (book2.txt)")
        plan = c.get("/api/jobs/cards/plan").json()
        check(plan["todo"] >= 1 and plan["cost"] > 0 and "book2.txt" in plan["note"], f"book cards: the cost first ({plan['cost']})")
        check(c.post("/api/jobs/cards/start", headers=H).json()["started"], "book cards started")
        for _ in range(600):
            job = c.get("/api/themes").json()["jobs"]["cards"]
            if not job["running"]:
                break
            time.sleep(0.1)
        check(not job["error"] and "book card" in job["note"] and OPENAI["again"] >= 1,
              f"book cards made; a summary of the wrong length is asked again ({job['note'] or job['error']})")
        books = {x["file_id"]: x for x in c.get("/api/bookcards").json()["books"]}
        check(books[bk["id"]]["title"] == "سمعة الدول" and books[bk["id"]]["card"] == "made"
              and books[bk["id"]]["authors"] == "Simon Anholt", "the book has its real name")
        card = c.get(f"/api/bookcards/{bk['id']}").json()["card"]
        check(all(s in card for s in ("## 1. Summary", "## 2. What in this book matches Dr. Aziz", "## 3. Key points",
                                      "## 4. Knowledge card", "**Reference:** Simon Anholt, سمعة الدول")),
              "the card: reference + its 4 parts")
        check("“Reputation is a strategic asset of the nation”" in card and f"(p. 2, PDF p. 4 [D{bk['id']}." in card
              and "Cite as: Simon Anholt, سمعة الدول, p. 2." in card, "a key point: its quote, printed page, PDF page, [D..], cite line")
        check("not in the book at all" not in card and "were not found in the text and were taken out" in card,
              "a made-up quote is taken out")
        check("p. 9999" not in card and "p. 999" not in card, "pages outside the book are dropped")
        hits = json.loads(advisor.run_tool("search_documents", {"query": "strategic asset", "folder": None, "limit": None},
                                           looked)[0])["hits"]
        check(any(h.get("book", "").startswith("سمعة الدول") for h in hits if h["file_id"] == bk["id"]),
              "search results show the book's real name")
        src = advisor.sources_of(f"A point [D{bk['id']}.1].", {})
        check(src[0]["ok"] and src[0]["name"] == "سمعة الدول" and "book2.txt" in src[0]["file"]
              and "Simon Anholt" in src[0]["file"], "an answer's sources show the book's real title (file + author on hover)")
        part = c.get(f"/api/parts/{bk['id']}/1").json()
        check(part["title"] == "سمعة الدول" and part["authors"] == "Simon Anholt" and part["name"] == "book2.txt"
              and "esc(p.title || p.name)" in c.get("/static/app.js").text,
              "the page viewer shows the book's real name (its file name on the small line)")
        one, _ = advisor.run_tool("search_documents", {"query": "zzqx", "other_language": None, "folder": None,
                                                       "limit": 4}, looked)
        two, st = advisor.run_tool("search_documents", {"query": "zzqx", "other_language": "سمعة الدولة", "folder": None,
                                                        "limit": 4}, looked)
        check(not json.loads(one)["hits"] and json.loads(two)["hits"] and "سمعة الدولة" in st
              and "other_language" in advisor.DOC_TOOLS[0]["parameters"]["required"]
              and "Two languages, always" in advisor.instructions(False),
              "an English search runs in Arabic too (other_language)")
        lib = c.get("/api/library/files", params={"folder": "Books/Uploaded/Scans"}).json()["files"]
        check(lib and lib[0]["title"].startswith("سمعة الدول") and lib[0]["name"] == "book2.txt",
              "the Library shows the book's real name next to its file name")
        got = json.loads(advisor.run_tool("book_cards", {"file_id": bk["id"]}, looked)[0])
        check("## 3. Key points" in got["card"] and got["reference"].startswith("Simon Anholt"), "the AI reads it with book_cards")
        check("error" in json.loads(advisor.run_tool("book_cards", {"file_id": 99999}, looked)[0]), "no card: the reason")
        bx = c.get(f"/api/bookcards/{bk['id']}/download", params={"fmt": "docx"})
        check(bx.status_code == 200 and any("Key points" in p.text for p in _Doc(io.BytesIO(bx.content)).paragraphs),
              "the card as Word")
        check(c.get("/api/jobs/cards/plan").json()["todo"] == 0, "nothing left to do: the cards are kept")
        check("cards" in c.get("/static/app.js").text and 'id="researchToggle"' in c.get("/").text,
              "the page: 5. Book cards, the Research button")
        check("Themes" in c.get("/static/app.js").text and 'id="view-themes"' in c.get("/").text, "Themes and Lectures pages")
        js = c.get("/static/app.js").text
        check("What would you like to know?" in js and "His research partner" not in js and "EXAMPLES" not in js
              and 'class="stats"' not in js and "check every source" not in c.get("/").text,
              "a clean start screen: only the heading above the question box")
        check("async function pollJobs()" in js and "setTimeout(pollJobs, 3000)" in js
              and "setTimeout(() => S.view === \"themes\" && loadThemes(), 3000)" not in js
              and "data-guide-upload" in js and "hidden></label>" not in js[js.index("async function loadGuide"):],
              "a running job updates only its card; his guide's file box is outside the redrawn part")

        # --- /admin: disk space, its own login -------------------------------------------------------------------
        check(c.get("/admin").status_code == 200 and "System manager" in c.get("/admin").text, "/admin page")
        check(c.get("/api/admin/space").status_code == 401, "the user login is not the admin login")
        check(c.post("/api/admin/login", json={"username": "boss", "password": "no"}, headers=H).status_code == 401,
              "wrong admin password")
        check(c.post("/api/admin/login", json={"username": "boss", "password": "admin pw"}, headers=H).status_code == 200,
              "admin login")
        s = c.get("/api/admin/space").json()
        rows = {r["key"]: r for r in s["rows"]}
        check(s["disk_total"] > s["disk_free"] > 0 and s["agent_total"] > 0, f"disk: {s['disk_free']} free of {s['disk_total']}")
        check(rows["phd_files"]["bytes"] > 0 and rows["papers"]["bytes"] > 0 and rows["paper_files"]["bytes"] >= len(pdf),
              "phd.db, papers.db and the uploaded files are measured")
        check(sum(r["bytes"] for r in s["rows"]) == s["agent_total"], "the rows add up to the agent's total")
        c.post("/api/admin/logout", headers=H)
        check(c.get("/api/admin/space").status_code == 401, "admin log out")
    print(f"\nFAKE TEST OK - {CHECKS['n']} checks ({OPENAI['ocr']} OCR, {OPENAI['translate']} translations, "
          f"{OPENAI['check']} paper checks - all fake)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
