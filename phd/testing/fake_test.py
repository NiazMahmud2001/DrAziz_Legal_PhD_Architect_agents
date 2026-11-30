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
OPENAI = {"requests": [], "ocr": 0, "translate": 0, "check": 0, "map": 0, "tag": 0, "voice": 0, "embed": 0}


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
                        "restore_themes", "theme_pages", "start_job", "save_lecture", "his_voice", "related_papers"],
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
        check("Themes" in c.get("/static/app.js").text and 'id="view-themes"' in c.get("/").text, "Themes and Lectures pages")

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
