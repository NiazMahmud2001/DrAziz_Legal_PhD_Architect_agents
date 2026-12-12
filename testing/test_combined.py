"""Tests the whole combined service for real: run_all.py starts the hub + the Legal agent + the PhD agent (in a temp

data folder, port 8150, a FAKE OpenAI). Checks his one login, the cards, the one-time links into the agents, the agents'

pages, API, streaming answers and /phd/admin through the hub, and that a link cannot be used twice. No real AI, no cost.



    python testing\\test_combined.py

"""

import json

import os

import subprocess

import sys

import tempfile

import threading

import time

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pathlib import Path



import httpx



HERE = Path(__file__).resolve().parent.parent

PORT = 8150
INNER = 8160            # the test's agents: 8161, 8162 - never the ports of the real app (8101, 8102), which may be running
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
for _port in (PORT, INNER + 1, INNER + 2):
    try:
        httpx.get(f"http://127.0.0.1:{_port}/healthz", timeout=1)
        sys.exit(f"Port {_port} is in use: stop what runs there, then test again.")
    except httpx.HTTPError:
        pass

BASE = f"http://127.0.0.1:{PORT}"

H = {"x-requested-with": "dr-aziz-agents"}

fails = []





def ok(cond, what):

    print(("PASS " if cond else "FAIL ") + what)

    if not cond:

        fails.append(what)





class FakeOpenAI(BaseHTTPRequestHandler):

    def log_message(self, *a):

        pass



    def do_POST(self):

        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))

        usage = {"input_tokens": 10, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 5}

        if body.get("stream"):

            self.send_response(200)

            self.send_header("Content-Type", "text/event-stream")

            self.end_headers()

            for e in ({"type": "response.output_text.delta", "delta": "Hello "},

                      {"type": "response.output_text.delta", "delta": "Dr. Aziz."},

                      {"type": "response.output_item.done", "item": {"type": "message", "content": [

                          {"type": "output_text", "text": "Hello Dr. Aziz.", "annotations": []}]}},

                      {"type": "response.completed", "response": {"usage": usage}}):

                self.wfile.write(("data: " + json.dumps(e) + "\n\n").encode())

                self.wfile.flush()

                time.sleep(0.05)

            return

        raw = json.dumps({"status": "completed", "usage": usage, "output": [

            {"type": "message", "content": [{"type": "output_text", "text": "ok"}]}]}).encode()

        self.send_response(200)

        self.send_header("Content-Type", "application/json")

        self.end_headers()

        self.wfile.write(raw)





fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeOpenAI)

threading.Thread(target=fake.serve_forever, daemon=True).start()

data = Path(tempfile.mkdtemp(prefix="combined_"))

(data / "phd").mkdir()

src = Path(r"D:\0_Hotel_BAZ\0_DR_Aziz_Phd_Agent\Other Code\data\phd_files.db")
if src.is_file():                                           # a COPY of his PhD database (only read), so a question works

    import shutil

    shutil.copy(src, data / "phd" / "phd_files.db")

env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENAI", "HUB_", "APP_", "ADMIN_", "SECRET_KEY",

                                                                  "DATA_DIR", "PORT", "EMAIL_"))}

env.update({"DATA_DIR": str(data), "PORT": str(PORT), "OPEN_BROWSER": "false", "HUB_USERNAME": "draziz",

            "HUB_PASSWORD": "hub pw", "APP_USERNAME": "draziz", "APP_PASSWORD": "agent pw", "SECRET_KEY": "test-key",

            "ADMIN_USERNAME": "boss", "ADMIN_PASSWORD": "admin pw", "OPENAI_API_KEY": "sk-fake",

            "OPENAI_BASE_URL": f"http://127.0.0.1:{fake.server_port}/v1", "WEB_SEARCH": "false",

            "PHD__OPENAI_REASONING_EFFORT": "low", "PYTHONIOENCODING": "utf-8",
            "NO_DOTENV": "1", "AGENT_PORT_BASE": str(INNER)})                              # never the real .env (its keys and addresses)

proc = subprocess.Popen([sys.executable, str(HERE / "run_all.py")], cwd=str(HERE), env=env,

                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")

log = []

threading.Thread(target=lambda: [log.append(line) for line in proc.stdout], daemon=True).start()

try:

    c = httpx.Client(base_url=BASE, follow_redirects=False, timeout=30)

    for _ in range(120):                                    # wait for the hub and both agents

        try:

            if all(c.get(p).status_code == 200 for p in ("/healthz", "/phd/healthz", "/legal/healthz")):

                break

        except httpx.HTTPError:

            pass

        time.sleep(0.5)

    else:

        print("".join(log[-40:]))

    ok(c.get("/phd/healthz").status_code == 200 and c.get("/legal/healthz").status_code == 200,

       "run_all started the hub and both agents")

    r = c.get("/")

    ok(r.status_code == 303 and r.headers["location"] == "/login", "the hub asks for his login")

    ok(c.post("/api/login", json={"username": "draziz", "password": "no"}, headers=H).status_code == 401, "wrong password")

    r = c.post("/api/login", json={"username": "draziz", "password": "hub pw"}, headers=H)

    ok(r.status_code == 200 and "max-age=15552000" in r.headers.get("set-cookie", "").lower(),

       "login: the cookie lasts 180 days (about 6 months)")

    me = c.get("/api/me").json()

    ready = {a["key"]: a["ready"] for a in me["agents"]}

    ok(ready == {"legal": True, "phd": True, "architect": False}, f"the cards: {ready}")
    arch = next(a for a in me["agents"] if a["key"] == "architect")
    ok(arch["links"] == [{"label": "Planner 5D", "url": "https://planner5d.com/", "browser": "chrome"}]
       and all(not a["links"] for a in me["agents"] if a["key"] != "architect"),
       "the Architect card has the Planner 5D button, set to Google Chrome (only that card)")
    js = c.get("/static/hub.js").text
    ok('target="_blank"' in js and 'rel="noopener noreferrer"' in js and "window.open(" in js and "win.opener = null" in js,
       "an outside website opens in a new window, never in the hub's own window")
    ok('"googlechromes://"' in js and "package=com.android.chrome" in js and "S.browser_fallback_url" in js,
       "Planner 5D opens in the Chrome app on iPhone / iPad (googlechromes://) and Android (intent)")

    ok("Dr. Aziz Agents" in c.get("/").text and c.get("/static/hub.js").status_code == 200, "the hub page")



    # --- a card -> the PhD agent, already logged in ------------------------------------------------------

    r = c.get("/hub/go/phd")

    link = r.headers.get("location", "")

    ok(r.status_code == 303 and link.startswith("/phd/sso?t="), f"a card makes a one-time link: {link[:30]}…")

    r = c.get(link)

    ok(r.status_code == 303 and r.headers["location"] == "/phd/" and "phd_advisor_login" in r.headers.get("set-cookie", ""),

       "the PhD agent takes the link, logs this device in, opens /phd/")

    r2 = c.get("/phd/")

    ok(r2.status_code == 200 and 'src="static/app.js' in r2.text and 'src="/static' not in r2.text,
       "the PhD page, with relative links")

    ok(c.get("/phd/static/app.js").status_code == 200 and c.get("/phd/static/style.css").status_code == 200,

       "its script and style load under /phd/")

    me = c.get("/phd/api/me").json()

    ok(me.get("hub") == "/hub" and me.get("owner"), "the PhD agent knows the hub (the ← All agents link)")

    again = httpx.Client(base_url=BASE, follow_redirects=False).get(link)

    ok(again.status_code == 303 and again.headers["location"] == "/hub/", "the same link cannot be used twice")

    ok(c.get("/phd").status_code == 307 and c.get("/phd").headers["location"] == "/phd/", "/phd -> /phd/")



    # --- streaming answer through the hub ---------------------------------------------------------------

    r = c.post("/phd/api/ask", json={"question": "Hello?", "web": False}, headers={"x-requested-with": "phd-advisor"})

    events = [json.loads(x[6:]) for x in r.text.splitlines() if x.startswith("data: ")]

    ok(r.status_code == 200 and events and events[-1].get("type") == "done" and "Hello Dr. Aziz." in events[-1]["answer"],

       "a question to the PhD agent streams its answer through the hub")

    ok(c.post("/phd/api/ask", json={"question": "x"}).status_code == 403, "the agent still wants its app header")



    # --- /phd/admin through the hub -------------------------------------------------------------------

    ok(c.get("/phd/admin").status_code == 200, "/phd/admin page")

    ok(c.get("/phd/api/admin/databases").status_code == 401, "/phd/admin has its own login")

    A = {"x-requested-with": "phd-advisor"}

    ok(c.post("/phd/api/admin/login", json={"username": "boss", "password": "admin pw"}, headers=A).status_code == 200,

       "system manager login at /phd/admin")

    dbs = c.get("/phd/api/admin/databases").json()["databases"]

    ok(len(dbs) == 5, "the five database rows")

    big = b"x" * (3 * 1024 * 1024)

    r = c.put("/phd/api/admin/db/books?mode=new", content=big, headers=A)

    ok(r.status_code == 400 and "SQLite" in r.json()["detail"], "a 3 MB upload goes through the hub (and junk is refused)")

    # --- /legal/admin through the hub: the same system-manager login ---------------------------------------
    import gzip
    import sqlite3

    tiny = data / "tiny_legal.db"                           # a made-up legal.db (2 files, 3 pages)
    con = sqlite3.connect(tiny)
    con.executescript("CREATE TABLE files(id INTEGER PRIMARY KEY, folder TEXT, name TEXT, status TEXT, parts INTEGER);"
                      "CREATE TABLE parts(id INTEGER PRIMARY KEY, file_id INTEGER, status TEXT);"
                      "CREATE TABLE search(text);"
                      "INSERT INTO files VALUES (1, 'Court', 'a.pdf', 'done', 2), (2, 'Court', 'b.pdf', 'done', 1);"
                      "INSERT INTO parts VALUES (1, 1, 'done'), (2, 1, 'done'), (3, 2, 'check');")
    con.commit()
    con.close()
    L = {"x-requested-with": "legal-advisor"}
    r = c.get("/legal/admin")
    ok(r.status_code == 200 and 'src="static/admin.js"' in r.text and c.get("/legal/static/admin.js").status_code == 200,
       "/legal/admin page, with relative links")
    ok(c.get("/legal/api/admin/space").status_code == 401, "/legal/admin has its own login")
    ok(c.post("/legal/api/admin/login", json={"username": "boss", "password": "admin pw"}, headers=L).status_code == 200,
       "the same system-manager login at /legal/admin")
    sp = c.get("/legal/api/admin/space").json()
    ok(sp["disk_free"] > 0 and Path(sp["data_dir"]).name == "legal", "/legal/admin shows the disk and data\\legal")
    r = c.put("/legal/api/admin/legal-db", content=gzip.compress(tiny.read_bytes()), headers=L)
    ok(r.status_code == 200 and r.json()["counts"] == {"files": 2, "parts": 3, "waiting": 0},
       f"a legal.db.gz upload through the hub: {r.text[:120]}")
    ok((data / "legal" / "legal.db").is_file(), "it lands in data\\legal\\legal.db")



    # --- the Legal agent ---------------------------------------------------------------------------------

    r = c.get(c.get("/hub/go/legal").headers["location"])

    ok(r.status_code == 303 and r.headers["location"] == "/legal/", "the Legal card logs in and opens /legal/")

    r = c.get("/legal/")

    ok(r.status_code == 200 and 'src="static/app.js"' in r.text and c.get("/legal/api/me").json().get("hub") == "/hub",

       "the Legal page and API under /legal/")
    ok(c.get("/legal/api/settings").json()["library"]["files"] == 2, "his Legal app uses the uploaded legal.db")
    ok(c.put("/legal/api/legal-db", content=tiny.read_bytes(), headers=L).status_code in (404, 405),
       "no legal.db upload in his Settings any more")



    # --- a new device: the agents send it to the hub's login ---------------------------------------------

    n = httpx.Client(base_url=BASE, follow_redirects=False)

    r = n.get("/phd/")

    ok(r.status_code == 303 and r.headers["location"] == "/hub/go/phd", "not logged in: the PhD agent sends him to the hub")

    r = n.get("/hub/go/phd")

    ok(r.status_code == 303 and r.headers["location"] == "/login?next=/hub/go/phd", "the hub asks for the login first")

    ok(n.get("/legal/login").headers.get("location") == "/hub/go/legal", "the agent's own login page leads to the hub")

    ok(n.get("/phd/api/me").status_code == 401, "and its API is closed")

    r = c.post("/api/logout", headers=H)

    ok(c.get("/").status_code == 303, "log out of the hub")

finally:

    proc.terminate()

    try:

        proc.wait(20)

    except subprocess.TimeoutExpired:

        proc.kill()

time.sleep(1)

closed = True

for port in (INNER + 1, INNER + 2):

    try:

        httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=2)

        closed = False

    except httpx.HTTPError:

        pass

ok(closed, "stopping run_all stops the agents too")

print("\nALL PASS" if not fails else f"\n{len(fails)} FAILED: {fails}\n" + "".join(log[-30:]))

