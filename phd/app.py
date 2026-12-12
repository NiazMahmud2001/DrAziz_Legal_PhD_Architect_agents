"""Dr. Aziz's PhD Advisor: the web app (FastAPI) and its commands.

    python app.py                 start it (on the PC: http://127.0.0.1:8030)
    python app.py copy-db [file]  copy phd.db from ..\\Other Code\\data (or the file / .gz given) into data\\
    python app.py vectors         build the meaning search (shows the cost and asks first)
    python app.py new-secret      print a new SECRET_KEY line for .env
    python app.py check           show what is set up (keys are never printed)

Pages: /  (Ask, Library with Upload, Settings)  and  /admin  (system manager: disk space, download / upload the
PhD database; its own login).
"""
import hashlib
import hmac
import json
import re
import shutil
import sys
import threading
import time
import uuid
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field

import advisor
import ai
import bookcards
import config
import library
import papers
import store
import themes
import uploads
import vectors
import works

STATIC = config.HERE / "static"
COOKIE = "phd_advisor_login"
ADMIN_COOKIE = "phd_advisor_admin"
CSRF_HEADER = "x-requested-with"  # every change (POST/PUT/PATCH/DELETE) must carry it: other sites cannot
CSRF_VALUE = "phd-advisor"
PUBLIC = {"/login", "/api/login", "/sso", "/healthz", "/static/style.css", "/static/login.js", "/static/icon.svg",
          "/admin", "/static/admin.js", "/api/admin/login"}


# ============================================================================================
# Login: user name + password from .env; the device then stays logged in for LOGIN_DAYS.
# The cookie is signed with SECRET_KEY, so it also survives restarts and new deploys. Changing the
# password (or SECRET_KEY) logs out every device.
# ============================================================================================
def _secret():
    key = config.SECRET_KEY or f"phd-advisor|{config.APP_USERNAME}|{config.APP_PASSWORD}"
    return key.encode()


def _login_stamp(user=None, password=None):
    """Changes when the user name or password changes, so old cookies stop working."""
    user = config.APP_USERNAME if user is None else user
    password = config.APP_PASSWORD if password is None else password
    return hmac.new(_secret(), f"{user}\x00{password}".encode(), hashlib.sha256).hexdigest()[:16]


def make_token(seconds, stamp):
    expires = int(time.time() + seconds)
    payload = f"{expires}.{stamp}"
    return payload + "." + hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()


def _token_good(token, stamp):
    try:
        expires, got, sig = (token or "").split(".")
        good = hmac.new(_secret(), f"{expires}.{got}".encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, good) and hmac.compare_digest(got, stamp) and int(expires) > time.time()
    except (ValueError, TypeError):
        return False


def token_ok(token):
    return bool(config.APP_USERNAME and config.APP_PASSWORD) and _token_good(token, _login_stamp())


def _admin_stamp():
    return "a" + _login_stamp(config.ADMIN_USERNAME, config.ADMIN_PASSWORD)[1:]


def admin_ok(request):
    return config.ADMIN_ON and _token_good(request.cookies.get(ADMIN_COOKIE), _admin_stamp())


# ============================================================================================
# One login for all his agents: the hub ("Dr. Aziz Agents", HUB_URL) sends him in with /sso?t=<payload>.<signature>,
# signed with SSO_SECRET (shared only with the hub), valid for 60 seconds and only once. This device is then logged
# in here for LOGIN_DAYS, as with the password.
# ============================================================================================
SSO_AGENT = "phd"
_SSO_USED = {"seen": {}, "lock": threading.Lock()}


def sso_ok(token):
    """The hub's one-time link: right signature, for this agent, not expired, not used before."""
    import base64
    import json as _json

    if not config.SSO_SECRET:
        return False
    try:
        body, sig = (token or "").split(".")
        good = hmac.new(config.SSO_SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good):
            return False
        data = _json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except (ValueError, TypeError):
        return False
    now = time.time()
    if data.get("a") != SSO_AGENT or int(data.get("e") or 0) < now:
        return False
    with _SSO_USED["lock"]:
        for n, until in list(_SSO_USED["seen"].items()):
            if until < now:
                del _SSO_USED["seen"][n]
        if data.get("n") in _SSO_USED["seen"]:
            return False
        _SSO_USED["seen"][data.get("n")] = int(data["e"]) + 5
    return True


def _hub_on():
    return bool(config.HUB_URL and config.SSO_SECRET)


def _login_page_url():
    return f"{config.HUB_URL}/go/{SSO_AGENT}" if _hub_on() else "/login"


_WRONG = {"tries": {}, "lock": threading.Lock()}


def _ip(request):
    return (request.client.host if request.client else "") or "?"


def _https(request):
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "") == "https"


def _check_password(request, user, password, want_user, want_password, who):
    """Both logins: at most LOGIN_MAX_WRONG wrong tries from one address in 15 minutes."""
    ip, now = _ip(request), time.time()
    with _WRONG["lock"]:
        tries = [t for t in _WRONG["tries"].get(ip, []) if now - t < 900]
        _WRONG["tries"][ip] = tries
    if len(tries) >= config.LOGIN_MAX_WRONG:
        raise HTTPException(429, "Too many wrong passwords. Wait 15 minutes, then try again.")
    ok_user = hmac.compare_digest(user.strip().lower().encode(), want_user.lower().encode())
    ok_pass = hmac.compare_digest(password.encode(), want_password.encode())
    if not (ok_user and ok_pass):
        with _WRONG["lock"]:
            _WRONG["tries"].setdefault(ip, []).append(now)
            count = len(_WRONG["tries"][ip])
        store.log(f"{who} login failed", f"wrong user name or password ({count} in 15 min)", ip)
        time.sleep(0.7)
        raise HTTPException(401, "Wrong user name or password.")
    with _WRONG["lock"]:
        _WRONG["tries"].pop(ip, None)


# ============================================================================================
# The app
# ============================================================================================
@asynccontextmanager
async def lifespan(_app):
    try:
        library.ensure_present()
    except Exception as err:
        store.log("database", f"could not take over the old phd.db: {err}")
    try:
        uploads.cleanup()  # files attached but never sent with a question
    except Exception as err:
        store.log("files", f"could not clean up: {err}")
    try:
        resumed = papers.resume()  # uploads that were still being read when the server stopped
        if resumed:
            store.log("files", f"reading {resumed} uploaded papers on (after a restart)")
    except Exception as err:
        store.log("files", f"could not resume the uploads: {err}")
    store.log("started", f"model {config.OPENAI_MODEL}, AI {'on' if config.AI_ON else 'OFF'}")
    yield


app = FastAPI(title="PhD Advisor", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def gate(request: Request, call_next):
    path = request.url.path
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        return JSONResponse({"detail": "Refused (missing app header)."}, status_code=403)
    is_admin = path.startswith("/api/admin/")  # the system manager's own login, checked by each of these
    if config.LOGIN_REQUIRED and path not in PUBLIC and not is_admin and not token_ok(request.cookies.get(COOKIE)):
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Please log in."}, status_code=401)
        return RedirectResponse(_login_page_url(), status_code=303)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers.setdefault("Content-Security-Policy",
                                "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/static/"):          # re-checked on every load (304 when unchanged): a deploy shows at once
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/sso")
def sso(request: Request, t: str = ""):
    """In from the hub: a good one-time link logs this device in (for LOGIN_DAYS) and opens the app."""
    if not config.SSO_SECRET:
        raise HTTPException(404, "Not set up (SSO_SECRET).")
    if not sso_ok(t):
        store.log("login failed", "a link from the hub was wrong, old or used twice", _ip(request))
        return RedirectResponse(f"{config.HUB_URL}/" if config.HUB_URL else "/login", status_code=303)
    store.log("login", f"from the hub, for {config.LOGIN_DAYS} days", _ip(request))
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(COOKIE, make_token(config.LOGIN_DAYS * 86400, _login_stamp()), max_age=config.LOGIN_DAYS * 86400, httponly=True, samesite="lax",
                        secure=_https(request), path="/")
    return response


@app.get("/login")
def login_page(request: Request):
    if _hub_on() and not token_ok(request.cookies.get(COOKIE)):
        return RedirectResponse(_login_page_url(), status_code=303)   # his one login is the hub's
    if not config.LOGIN_REQUIRED or token_ok(request.cookies.get(COOKIE)):
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC / "login.html", headers={"Cache-Control": "no-store"})


class LoginIn(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=500)


@app.post("/api/login")
def login(data: LoginIn, request: Request):
    if not (config.APP_USERNAME and config.APP_PASSWORD):
        raise HTTPException(503, "Login is not set up: put APP_USERNAME and APP_PASSWORD in .env "
                                 "(or Render -> Environment) and restart.")
    _check_password(request, data.username, data.password, config.APP_USERNAME, config.APP_PASSWORD, "user")
    store.log("login", f"logged in for {config.LOGIN_DAYS} days", _ip(request))
    response = JSONResponse({"ok": True})
    response.set_cookie(COOKIE, make_token(config.LOGIN_DAYS * 86400, _login_stamp()),
                        max_age=config.LOGIN_DAYS * 86400, httponly=True, samesite="lax", secure=_https(request), path="/")
    return response


@app.post("/api/logout")
def logout(request: Request):
    store.log("logout", "this device", _ip(request))
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE, path="/")
    return response


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/me")
def me():
    return {"user": config.APP_USERNAME or config.OWNER_NAME, "login": config.LOGIN_REQUIRED, "hub": config.HUB_URL,
            "owner": config.OWNER_NAME, "model": config.OPENAI_MODEL,
            "ai_on": config.AI_ON, "web_default": config.WEB_SEARCH, "login_days": config.LOGIN_DAYS,
            "library": library.stats(), "meaning": vectors.status()["docs"] > 0}


# --- asking ---------------------------------------------------------------------------------
class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=12000)
    chat_id: int | None = None
    web: bool | None = None
    attachments: list[int] = Field(default_factory=list, max_length=uploads.MAX_FILES)
    mode: str | None = Field(default=None, max_length=20)   # "research" = 🔬 Research


def _sse(event):
    return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"


@app.post("/api/ask")
def ask(data: AskIn, request: Request):
    if not config.AI_ON:
        raise HTTPException(400, "AI is off: put OPENAI_API_KEY in .env (or Render -> Environment) and restart.")
    if not library.available():
        raise HTTPException(400, "There are no papers yet: run python app.py copy-db, upload phd.db in Settings, "
                                 "or upload a paper in the Library.")
    question = data.question.strip()
    chat_id = data.chat_id if data.chat_id and store.chat_exists(data.chat_id) else None
    is_new = chat_id is None
    if is_new:
        chat_id = store.new_chat(question.replace("\n", " ")[:90])
    try:
        files = uploads.attach(data.attachments, chat_id)
    except uploads.UploadError as err:
        if is_new:
            store.delete_chat(chat_id)
        raise HTTPException(400, str(err))
    past = store.messages(chat_id)
    research = data.mode == "research"
    meta = {"attachments": [u["id"] for u in files]} if files else {}
    if research:
        meta["mode"] = "research"
    store.add_message(chat_id, "user", question, meta=meta or None)
    store.log("question", question.replace("\n", " ")[:300] + (f" (+{len(files)} files)" if files else ""), _ip(request))
    web = config.WEB_SEARCH if data.web is None else data.web

    def events():
        yield _sse({"type": "chat", "chat_id": chat_id})
        partial, saved, steps = "", False, []
        try:
            for event in advisor.answer(question, past, web, files, chat_id, "research" if research else ""):
                if event["type"] == "delta":
                    partial += event["text"]
                elif event["type"] == "status":
                    steps.append(event["text"])
                elif event["type"] == "done":
                    meta = {k: event[k] for k in ("looked", "web", "usage", "cost", "model")}
                    meta["steps"] = steps
                    event["message_id"] = store.add_message(chat_id, "assistant", event["answer"], event["sources"], meta)
                    saved = True
                yield _sse(event)
        except ai.AIError as err:
            store.add_message(chat_id, "assistant", partial + f"\n\n⚠️ {err}", advisor.sources_of(partial, {}),
                              {"error": True})
            saved = True
            store.log("AI problem", str(err)[:300])
            yield _sse({"type": "error", "text": str(err)})
        except Exception as err:
            store.add_message(chat_id, "assistant", partial + f"\n\n⚠️ Something went wrong: {err}", [], {"error": True})
            saved = True
            store.log("error", f"{type(err).__name__}: {err}"[:300])
            yield _sse({"type": "error", "text": f"Something went wrong: {type(err).__name__}: {err}"})
        finally:
            if not saved and partial.strip():  # the page was closed or Stop was pressed
                store.add_message(chat_id, "assistant", partial + "\n\n*(stopped)*",
                                  advisor.sources_of(partial, {}), {"stopped": True})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# --- chats ----------------------------------------------------------------------------------
@app.get("/api/chats")
def chats():
    return {"chats": store.list_chats()}


@app.get("/api/chats/{chat_id}")
def chat(chat_id: int):
    if not store.chat_exists(chat_id):
        raise HTTPException(404, "This chat does not exist.")
    files = {u["id"]: uploads.info(u) for u in uploads.for_chat(chat_id)}
    messages = store.messages(chat_id)
    for m in messages:
        ids = m["meta"].get("attachments") or []
        if ids:
            m["attachments"] = [files[i] for i in ids if i in files]
    return {"chat_id": chat_id, "messages": messages}


class RenameIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@app.patch("/api/chats/{chat_id}")
def rename(chat_id: int, data: RenameIn):
    store.rename_chat(chat_id, data.title.strip())
    return {"ok": True}


@app.delete("/api/chats/{chat_id}")
def delete(chat_id: int, request: Request):
    if not store.chat_exists(chat_id):
        raise HTTPException(404, "This chat does not exist.")
    uploads.delete_for_chat(chat_id)  # its attached files go too
    store.delete_chat(chat_id)
    store.log("chat deleted", f"chat {chat_id}", _ip(request))
    return {"ok": True}


# --- files attached to a question -------------------------------------------------------------
@app.post("/api/uploads")
async def upload_file(request: Request):
    """One file as the raw request body; its name in the X-File-Name header (URL-encoded)."""
    name = unquote(request.headers.get("x-file-name", ""))
    limit = config.UPLOAD_MAX_MB * 1024 * 1024
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > limit:
            raise HTTPException(413, f"The file is too big: the most is {config.UPLOAD_MAX_MB} MB. To keep a big "
                                     "paper for good, upload it in the Library instead (any size).")
    try:
        info = uploads.save(name, bytes(data))
    except uploads.UploadError as err:
        raise HTTPException(400, str(err))
    store.log("file attached", f"{info['name']} ({max(1, round(info['size'] / 1024))} KB)", _ip(request))
    return info


@app.get("/api/uploads/{upload_id}")
def uploaded_file(upload_id: int):
    u = uploads.get(upload_id)
    path = uploads.file_path(u)
    if not u or not path or not path.is_file():
        raise HTTPException(404, "This file is not here (it may have been deleted with its chat).")
    kind = {".pdf": "application/pdf", **uploads.IMAGE_TYPES}.get(path.suffix.lower())
    if u["kind"] == "text":
        kind = "text/plain; charset=utf-8"
    return FileResponse(path, media_type=kind or "application/octet-stream", filename=u["name"],
                        content_disposition_type="inline" if kind else "attachment",
                        headers={"Content-Security-Policy": "sandbox"})


@app.delete("/api/uploads/{upload_id}")
def remove_upload(upload_id: int):
    """Takes back a file before its question is sent (files of a sent question stay with their chat)."""
    if not uploads.delete_unattached(upload_id):
        raise HTTPException(404, "This file cannot be removed (it is already part of a chat).")
    return {"ok": True}


# --- the papers -----------------------------------------------------------------------------
def _library_call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except library.NoLibrary as err:
        raise HTTPException(404, str(err))


@app.get("/api/library")
def library_folders():
    return {"folders": library.folders(), "stats": library.stats(), "can_upload": True,
            "collections": list(papers.COLLECTIONS)}


# --- papers uploaded in the Library (kept in papers.db; read here: text by code, scans by OCR) ----------------
@app.get("/api/papers")
def papers_list():
    return {"documents": papers.documents(), "can_upload": True, "ai_on": config.AI_ON}


@app.post("/api/papers")
async def papers_upload(request: Request):
    """One file as the raw body, any size (written straight to the disk). X-File-Name, X-Folder (optional) and
    X-Collection ("PhD files" or "Books"), URL-encoded."""
    name = Path(unquote(request.headers.get("x-file-name", "")).replace("\\", "/")).name.strip()[:200]
    folder = unquote(request.headers.get("x-folder", "")).strip()[:150]
    collection = unquote(request.headers.get("x-collection", "")).strip() or "PhD files"
    if not name:
        raise HTTPException(400, "The file has no name.")
    if uploads.NEVER.search(name):
        raise HTTPException(400, "Identity documents and password files are never read or sent to the AI (by their name).")
    tmp_dir = config.DATA_DIR / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    expected = int(request.headers.get("content-length") or 0)
    if expected and shutil.disk_usage(tmp_dir).free < expected * 2 + 100 * 1048576:
        raise HTTPException(507, "Not enough room on the server's disk for this file (see /admin).")
    tmp = tmp_dir / f"paper_{uuid.uuid4().hex}.part"
    size = 0
    try:
        with open(tmp, "wb") as fh:
            async for piece in request.stream():
                size += len(piece)
                fh.write(piece)
        if not size:
            raise HTTPException(400, "The file is empty.")
        try:
            info = await run_in_threadpool(papers.add, tmp, name, collection, folder)
        except papers.PaperError as err:
            raise HTTPException(400, str(err))
    finally:
        tmp.unlink(missing_ok=True)
    store.log("paper uploaded", f"{name} ({max(1, size // 1024)} KB) -> {info.get('folder', '')}"
              + (" (already there)" if info.get("duplicate") else ""), _ip(request))
    return info


@app.post("/api/papers/{file_id}/keep")
def papers_keep(file_id: int, request: Request):
    """He keeps a paper the AI thought was not related to his research: the AI uses it from now on."""
    try:
        info = papers.keep(file_id)
    except papers.PaperError as err:
        raise HTTPException(404, str(err))
    store.log("paper kept", f"D{file_id} {info.get('name', '')} (the AI thought it was not related)", _ip(request))
    return info


@app.delete("/api/papers/{file_id}")
def papers_delete(file_id: int, request: Request):
    if library.source_of(file_id) != "uploads":
        raise HTTPException(400, "Only papers uploaded here can be removed (the PhD files and books from the PC stay).")
    try:
        info = papers.delete(file_id)
    except papers.PaperError as err:
        raise HTTPException(404, str(err))
    store.log("paper removed", f"D{file_id} {info.get('name', '')}", _ip(request))
    return info


@app.get("/api/library/files")
def library_files(folder: str):
    files = _library_call(library.files_in, folder)
    names = bookcards.titles()                          # a book's real name (from its card)
    for f in files:
        f["title"] = names.get(f["id"], "")
    return {"files": files}


@app.get("/api/search")
def quick_search(q: str, folder: str = ""):
    """Keyword search for the Library page (no AI, no cost)."""
    return {"hits": _library_call(library.search, q, folder or None, 20, meaning=False)}


@app.get("/api/parts/{file_id}/{no}")
def view_part(file_id: int, no: int):
    p = _library_call(library.part, file_id, no)
    if p is None:
        raise HTTPException(404, "This page does not exist (or is never shown).")
    book = bookcards.name_of(file_id)                   # a book: its real name in the viewer (from its card)
    return {**p, **book} if book else p


@app.get("/api/files/{file_id}/first")
def first_part(file_id: int):
    info = _library_call(library.read, file_id, None, 1)
    for p in info.get("parts", []):
        if "note" not in p:
            return {"ref": p["ref"]}
    raise HTTPException(404, info.get("note") or info.get("error") or "This file has no readable page yet.")


@app.get("/api/original/{file_id}")
def original(file_id: int, request: Request):
    path = _library_call(library.original_path, file_id)
    if path is None:
        raise HTTPException(404, "The original file is not here (only its text).")
    name = path.name
    if library.source_of(file_id) == "uploads":  # stored as <id>.<ext>: give it its real name
        with library.connect(library.db_for(file_id)) as con:
            row = con.execute("SELECT name FROM files WHERE id=?", (file_id,)).fetchone()
        name = row["name"] if row else name
    store.log("original opened", name, _ip(request))
    kind = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(
        path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=kind, filename=name,
                        content_disposition_type="inline" if kind != "application/octet-stream" else "attachment",
                        headers={"Content-Security-Policy": "sandbox"})


# --- settings -------------------------------------------------------------------------------
# --- themes, jobs, lectures, his voice (themes.py) ----------------------------------------------------------
def _themes_call(fn, *args):
    try:
        return fn(*args)
    except themes.ThemeError as err:
        raise HTTPException(400, str(err))


@app.get("/api/themes")
def themes_overview():
    return themes.overview()


@app.get("/api/themes/{theme_id}/pages")
def themes_pages(theme_id: str):
    return _themes_call(themes.theme_pages, theme_id, 80)


@app.post("/api/themes/restore/{version}")
def themes_restore(version: int, request: Request):
    vid = _themes_call(themes.restore, version)
    store.log("themes", f"version {version} brought back as {vid}", _ip(request))
    return {"ok": True, "version": vid}


@app.get("/api/jobs/{job}/plan")
def job_plan(job: str):
    return _themes_call(themes.plan, job)


@app.post("/api/jobs/{job}/start")
def job_start(job: str, request: Request):
    started = _themes_call(themes.start, job)
    store.log(job, "started" if started else "already running", _ip(request))
    return {"started": started, "jobs": themes.jobs()}


@app.get("/api/related/{ref}")
def related_papers(ref: str):
    return themes.related(ref)


@app.get("/api/voice")
def his_voice():
    v = themes.voice("all", 1)
    return {"profile": v["profile"], "made": v["made"]}


@app.get("/api/guide")
def his_guide():
    """His own guide (the one in use, with its text) and every version."""
    g = themes.guide()
    return {"guide": {k: g[k] for k in ("id", "created", "name", "words")} if g else None,
            "text": g.get("text", ""), "versions": themes.guide_versions()}


@app.put("/api/guide")
async def guide_upload(request: Request):
    """A new version of his guide: the file as the raw request body, its name in X-File-Name (URL-encoded)."""
    name = unquote(request.headers.get("x-file-name", "")) or "guide.txt"
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > 30 * 1024 * 1024:
            raise HTTPException(413, "The file is too big for a guide (30 MB at most).")
    gid = _themes_call(themes.save_guide, name, bytes(data))
    store.log("his guide", f"version {gid} loaded: {name}", _ip(request))
    return his_guide()


@app.post("/api/guide/use/{gid}")
def guide_use(gid: int, request: Request):
    new = _themes_call(themes.use_guide, gid)
    store.log("his guide", f"version {gid} used again (as {new})", _ip(request))
    return his_guide()


@app.post("/api/guide/off")
def guide_off(request: Request):
    themes.guide_off()
    store.log("his guide", "turned off", _ip(request))
    return his_guide()


@app.get("/api/lectures")
def lectures_list():
    return {"lectures": themes.lectures()}


@app.get("/api/lectures/{lid}")
def lecture_get(lid: int):
    return _themes_call(themes.lecture, lid)


@app.get("/api/lectures/{lid}/download")
def lecture_download(lid: int, fmt: str = "md"):
    return _work_file(_themes_call(themes.lecture, lid), fmt)


@app.delete("/api/lectures/{lid}")
def lecture_delete(lid: int, request: Request):
    themes.delete_lecture(lid)
    store.log("lecture", f"deleted {lid}", _ip(request))
    return {"ok": True}


# --- his work: downloads; book cards ----------------------------------------------------------------------------
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _work_file(work, fmt):
    try:
        if fmt == "docx":
            return Response(works.to_docx(work), media_type=DOCX, headers=_attachment(works.file_name(work, "docx")))
        if fmt == "pptx":
            return Response(works.to_pptx(work), media_type=PPTX, headers=_attachment(works.file_name(work, "pptx")))
    except ImportError as err:
        raise HTTPException(400, f"Word / PowerPoint downloads need python-docx and python-pptx "
                                 f"(requirements.txt): {err}")
    return Response(works.to_markdown(work), media_type="text/markdown; charset=utf-8",
                    headers=_attachment(works.file_name(work, "md")))


def _attachment(name):
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}


@app.get("/api/bookcards")
def bookcards_list():
    return _library_call(bookcards.cards)


@app.get("/api/bookcards/{fid}")
def bookcard_get(fid: int):
    try:
        return bookcards.cards(fid)
    except bookcards.CardError as err:
        raise HTTPException(404, str(err))


@app.get("/api/bookcards/{fid}/download")
def bookcard_download(fid: int, fmt: str = "md"):
    c = bookcard_get(fid)
    title = (c["title"] or f"D{fid}") + " - book card"
    if fmt != "docx":
        return Response(c["card"], media_type="text/markdown; charset=utf-8",
                        headers=_attachment(works.file_name({"title": title}, "md")))
    body = c["card"].split("\n", 1)[1] if c["card"].startswith("# ") else c["card"]
    return _work_file({"title": title, "kind": "knowledge_card", "outline": body, "updated": c["made"]}, "docx")


@app.get("/api/settings")
def settings():
    return {"library": library.stats(), "meaning": vectors.status(),
            "usage": store.usage_totals(), "activity": store.activity(150),
            "setup": {"model": config.OPENAI_MODEL, "reasoning": config.OPENAI_REASONING_EFFORT,
                      "web_search": config.WEB_SEARCH, "ai_on": config.AI_ON, "login_days": config.LOGIN_DAYS,
                      "originals": any(p.is_dir() for p in config.ORIGINALS.values()), "data_dir": str(config.DATA_DIR),
                      "secret_key": bool(config.SECRET_KEY), "on_render": config.ON_RENDER}}


@app.get("/api/meaning/plan")
def meaning_plan():
    p = vectors.plan()
    return {"todo": len(p["todo"]), "stale": len(p["stale"]), "have": p["have"], "tokens": p["tokens"], "cost": p["cost"]}


@app.post("/api/meaning/build")
def meaning_build(request: Request):
    if not config.AI_ON:
        raise HTTPException(400, "AI is off: put OPENAI_API_KEY in .env.")
    started = vectors.start_background()
    store.log("meaning search", "build started", _ip(request))
    return {"started": started}


async def _receive(request, name):
    """The raw request body into a temporary file (any size up to MAX_DB_UPLOAD_MB, streamed to the disk)."""
    limit = config.MAX_DB_UPLOAD_MB * 1024 * 1024
    folder = config.DATA_DIR / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{name}_{uuid.uuid4().hex}.upload"
    size = 0
    try:
        with open(tmp, "wb") as fh:
            async for piece in request.stream():
                size += len(piece)
                if size > limit:
                    raise HTTPException(413, f"Too big: the most is {config.MAX_DB_UPLOAD_MB} MB (MAX_DB_UPLOAD_MB).")
                fh.write(piece)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp


@app.get("/api/admin/databases")
def admin_databases(request: Request):
    _need_admin(request)
    return {"databases": library.databases(), "uploaded": library.stats().get("uploaded", 0)}


@app.put("/api/admin/db/{key}")
async def admin_upload_db(key: str, request: Request, mode: str = "new"):
    """/admin: a file made by phd_ingest.py pack for one database, as the raw request body.
    mode=new: a NEW PART (only what the server did not have) is merged in; mode=whole: the database is replaced."""
    _need_admin(request)
    if key not in config.SOURCES:
        raise HTTPException(404, "No such database.")
    if mode not in ("new", "whole"):
        raise HTTPException(400, "mode must be new or whole.")
    tmp = await _receive(request, key)
    try:
        try:
            if mode == "new":
                counts = await run_in_threadpool(library.merge_new, key, tmp)
            else:
                counts = await run_in_threadpool(library.copy_db, tmp, None, key)
        except ValueError as err:
            raise HTTPException(400, str(err))
    finally:
        tmp.unlink(missing_ok=True)
    label = config.SOURCES[key]["label"]
    store.log("database", f"{label}: " + (f"new part merged ({counts['added']} added, {counts['replaced']} "
                                         f"replaced, {counts['removed']} removed)" if mode == "new" else
                                         f"replaced ({counts['files']} files, {counts['parts']} pages)"), _ip(request))
    return {"ok": True, "mode": mode, "counts": counts, "databases": library.databases()}


@app.get("/api/admin/download")
def admin_download(request: Request):
    """/admin: every database + the uploaded papers in one .zip, for the PC (python phd_ingest.py pull)."""
    _need_admin(request)
    if not library.available():
        raise HTTPException(404, "There is no database here yet.")
    out = config.DATA_DIR / "tmp" / f"download_{uuid.uuid4().hex}.zip"
    try:
        made = library.export_all(out)
    except Exception:
        out.unlink(missing_ok=True)
        raise
    store.log("database", "downloaded: " + ", ".join(f"{k} {n}" for k, n in made["databases"].items()), _ip(request))
    name = f"phd_from_render_{time.strftime('%Y-%m-%d_%H%M')}.zip"
    return FileResponse(out, media_type="application/zip", filename=name,
                        background=BackgroundTask(lambda: out.unlink(missing_ok=True)))


# --- /admin: the system manager (disk space); its own login --------------------------------------------------
def _size(path):
    path = Path(path)
    if path.is_file():
        return path.stat().st_size
    total = 0
    for p in path.rglob("*") if path.is_dir() else []:
        try:
            total += p.stat().st_size if p.is_file() else 0
        except OSError:
            pass
    return total


def _db_size(path):
    return sum(_size(Path(str(path) + x)) for x in ("", "-wal", "-shm"))


def space():
    """What this agent keeps on the disk, and the disk's free room."""
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    disk = shutil.disk_usage(config.DATA_DIR)
    stats = library.stats()
    with store.db() as con:
        chats = con.execute("SELECT COUNT(*) FROM chats").fetchone()[0]
        vecs = con.execute("SELECT COUNT(*) FROM vectors").fetchone()[0]
    icons = {"phd_files": "🎓", "books": "📚", "newspaper": "📰", "x_posts": "𝕏", "instagram": "📷"}
    rows = [{"key": key, "what": f"{icons.get(key, '📚')} {src['label']} ({key}.db, from the PC)",
             "bytes": _db_size(src["db"]), "detail": ""} for key, src in config.SOURCES.items()]
    rows += [
        {"key": "papers", "what": "📤 Papers uploaded in the app - their text (papers.db)",
         "bytes": _db_size(config.PAPERS_DB), "detail": f"{stats.get('uploaded', 0)} papers"},
        {"key": "paper_files", "what": "📄 The uploaded files themselves", "bytes": _size(config.PAPER_FILES), "detail": ""},
        {"key": "app", "what": "💬 Chats, meaning search, activity log (app.db)", "bytes": _db_size(config.APP_DB),
         "detail": f"{chats} chats, {vecs} meaning-search pieces, themes, lectures"},
        {"key": "attached", "what": "📎 Files attached to questions", "bytes": _size(uploads.folder()), "detail": ""},
        {"key": "tmp", "what": "⏳ Uploads in progress", "bytes": _size(config.DATA_DIR / "tmp"), "detail": ""},
    ]
    known = sum(r["bytes"] for r in rows)
    total = _size(config.DATA_DIR)
    rows.append({"key": "other", "what": "Other files in the data folder", "bytes": max(0, total - known), "detail": ""})
    return {"rows": rows, "agent_total": total, "disk_total": disk.total, "disk_used": disk.used, "disk_free": disk.free,
            "data_dir": str(config.DATA_DIR), "on_render": config.ON_RENDER,
            "library": stats, "papers_reading": sum(1 for d in papers.documents() if d["status"] == "reading")}


def _need_admin(request):
    if not config.ADMIN_ON:
        raise HTTPException(503, "The system manager login is not set up: add ADMIN_USERNAME and ADMIN_PASSWORD "
                                 "(in .env, or Render -> Environment), then restart.")
    if not admin_ok(request):
        raise HTTPException(401, "Please log in as system manager.")


@app.get("/admin")
def admin_page():
    return FileResponse(STATIC / "admin.html", headers={"Cache-Control": "no-store"})


@app.post("/api/admin/login")
def admin_login(data: LoginIn, request: Request):
    if not config.ADMIN_ON:
        raise HTTPException(503, "The system manager login is not set up: add ADMIN_USERNAME and ADMIN_PASSWORD "
                                 "(in .env, or Render -> Environment), then restart.")
    _check_password(request, data.username, data.password, config.ADMIN_USERNAME, config.ADMIN_PASSWORD, "admin")
    store.log("admin login", f"for {config.ADMIN_HOURS} hours", _ip(request))
    response = JSONResponse({"ok": True})
    response.set_cookie(ADMIN_COOKIE, make_token(config.ADMIN_HOURS * 3600, _admin_stamp()),
                        max_age=config.ADMIN_HOURS * 3600, httponly=True, samesite="strict", secure=_https(request),
                        path="/")
    return response


@app.post("/api/admin/logout")
def admin_logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(ADMIN_COOKIE, path="/")
    return response


@app.get("/api/admin/space")
def admin_space(request: Request):
    _need_admin(request)
    return space()


# ============================================================================================
# Commands
# ============================================================================================
def _ask_yes(text):
    try:
        return input(text + " Type yes: ").strip().lower() == "yes"
    except EOFError:
        return False


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    command = sys.argv[1] if len(sys.argv) > 1 else "serve"
    if command == "serve":
        import uvicorn

        if not config.LOGIN_REQUIRED:
            print("! LOGIN_REQUIRED=false: the pages open WITHOUT a login. Only for this PC, or behind an app that "
                  "logs in itself.")
        elif not (config.APP_USERNAME and config.APP_PASSWORD):
            print("! APP_USERNAME / APP_PASSWORD are not set in .env: nobody can log in until they are.")
        if not config.SECRET_KEY:
            print("! SECRET_KEY is not set: logins use a key made from the password. Run: python app.py new-secret")
        url = f"http://{'127.0.0.1' if config.HOST in ('0.0.0.0', '') else config.HOST}:{config.PORT}"
        print(f"PhD Advisor: {url}   system manager: {url}/admin   (model {config.OPENAI_MODEL}, "
              f"AI {'on' if config.AI_ON else 'OFF'})")
        if config.OPEN_BROWSER:
            threading.Timer(1.5, lambda: webbrowser.open(url)).start()
        uvicorn.run(app, host=config.HOST, port=config.PORT, proxy_headers=True,
                    forwarded_allow_ips="*" if config.ON_RENDER else "127.0.0.1", log_level="info")
    elif command == "copy-db":
        src_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else config.INGEST_DIR
        print(f"Copying the databases from {src_dir} ...")
        for key, src in config.SOURCES.items():
            path = src_dir / f"{key}.db"
            if not path.is_file():
                print(f"   {src['label']:<20} not there (skipped)")
                continue
            counts = library.copy_db(path, None, key)
            store.log("database", f"copied {key}.db: {counts['files']} files, {counts['parts']} pages")
            print(f"   {src['label']:<20} {counts['files']} files, {counts['parts']} readable pages"
                  + (f", {counts['waiting']} still waiting in phd_ingest.py" if counts["waiting"] else ""))
    elif command == "vectors":
        if not config.AI_ON:
            sys.exit("Set OPENAI_API_KEY in .env first.")
        p = vectors.plan()
        print(f"Meaning search: {p['have']} pieces have vectors; {len(p['todo'])} to make, {len(p['stale'])} old to remove.")
        if not p["todo"]:
            vectors.build()
            print("Nothing to send.")
            return
        print(f"This sends the English text of the papers to OpenAI ({config.EMBED_MODEL}):"
              f" about {p['tokens']:,} tokens = about ${p['cost']:.2f}.")
        if "--yes" not in sys.argv and not _ask_yes("Has Dr. Aziz agreed, and do you want to start?"):
            sys.exit("Stopped. Nothing was sent.")
        result = vectors.build(lambda d, t, c: print(f"  {d}/{t} pieces, ${c:.4f}", end="\r"))
        print(f"\nDone: {result['made']} pieces, {result['removed']} removed, ${result['cost']:.4f}.")
    elif command == "new-secret":
        import secrets

        print("SECRET_KEY=" + secrets.token_urlsafe(48))
        print("(Put this line in .env and in Render -> Environment. Changing it logs out every device.)")
    elif command == "check":
        s = library.stats()
        rows = [("Login", "OFF (LOGIN_REQUIRED=false)" if not config.LOGIN_REQUIRED else
                 "set" if config.APP_USERNAME and config.APP_PASSWORD else "MISSING (APP_USERNAME / APP_PASSWORD)"),
                ("Admin login", "set (/admin)" if config.ADMIN_ON else "missing (ADMIN_USERNAME / ADMIN_PASSWORD)"),
                ("SECRET_KEY", "set" if config.SECRET_KEY else "missing (python app.py new-secret)"),
                ("OpenAI", f"key set, model {config.OPENAI_MODEL}, thinking {config.OPENAI_REASONING_EFFORT}"
                 if config.AI_ON else "MISSING (OPENAI_API_KEY)"),
                ("Web search", "on" if config.WEB_SEARCH else "off"),
                ("Databases", f"{s['files']} files, {s['parts']} pages" if library.available()
                 else "MISSING - upload them in /admin, or: python app.py copy-db"),
                ("Uploaded papers", f"{s.get('uploaded', 0)} (papers.db)"),
                ("Original files", ", ".join(f"{k}: {v}" for k, v in config.ORIGINALS.items() if v.is_dir())
                 or "not here (only text)"),
                ("Meaning search", f"{vectors.status()['docs']} page pieces"),
                ("Data folder", str(config.DATA_DIR))]
        for name, value in rows:
            print(f"{name:16} {value}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
