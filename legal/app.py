"""Dr. Aziz's Legal Advisor: the web app (FastAPI) and its commands.

    python app.py                 start it (on the PC: http://127.0.0.1:8020)
    python app.py copy-db [file]  copy legal.db from ..\\other Code\\data (or the file given) into data\\
    python app.py vectors         build the meaning search (shows the cost and asks first)
    python app.py sync-emails     ask the email assistant to add its newest legal emails to the archive now
    python app.py new-secret      print a new SECRET_KEY line for .env
    python app.py check           show what is set up (keys are never printed)
"""
import hashlib
import hmac
import json
import shutil
import sys
import threading
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, unquote

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import advisor
import ai
import config
import emails
import library
import newpapers
import store
import uploads
import vectors

STATIC = config.HERE / "static"
COOKIE = "legal_advisor_login"
ADMIN_COOKIE = "legal_advisor_admin"
CSRF_HEADER = "x-requested-with"  # every change (POST/PUT/PATCH/DELETE) must carry it: other sites cannot
CSRF_VALUE = "legal-advisor"
PUBLIC = {"/login", "/api/login", "/sso", "/healthz", "/static/style.css", "/static/login.js", "/static/icon.svg",
          "/admin", "/static/admin.js", "/api/admin/login"}


# ============================================================================================
# Login: user name + password from .env; the device then stays logged in for LOGIN_DAYS.
# The cookie is signed with SECRET_KEY, so it also survives restarts and new deploys. Changing the
# password (or SECRET_KEY) logs out every device.
# ============================================================================================
def _secret():
    key = config.SECRET_KEY or f"legal-advisor|{config.APP_USERNAME}|{config.APP_PASSWORD}"
    return key.encode()


def _login_stamp():
    """Changes when the user name or password changes, so old cookies stop working."""
    return hmac.new(_secret(), f"{config.APP_USERNAME}\x00{config.APP_PASSWORD}".encode(), hashlib.sha256).hexdigest()[:16]


def make_token(days=None):
    expires = int(time.time() + (days or config.LOGIN_DAYS) * 86400)
    payload = f"{expires}.{_login_stamp()}"
    return payload + "." + hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()


def token_ok(token):
    try:
        expires, stamp, sig = (token or "").split(".")
        good = hmac.new(_secret(), f"{expires}.{stamp}".encode(), hashlib.sha256).hexdigest()
        return (hmac.compare_digest(sig, good) and hmac.compare_digest(stamp, _login_stamp())
                and int(expires) > time.time() and bool(config.APP_USERNAME and config.APP_PASSWORD))
    except (ValueError, TypeError):
        return False


# ============================================================================================
# One login for all his agents: the hub ("Dr. Aziz Agents", HUB_URL) sends him in with /sso?t=<payload>.<signature>,
# signed with SSO_SECRET (shared only with the hub), valid for 60 seconds and only once. This device is then logged
# in here for LOGIN_DAYS, as with the password.
# ============================================================================================
SSO_AGENT = "legal"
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


# ============================================================================================
# The app
# ============================================================================================
@asynccontextmanager
async def lifespan(_app):
    try:
        library.ensure_present()
    except Exception as err:
        store.log("database", f"could not take the shipped legal.db: {err}")
    try:
        uploads.cleanup()  # files uploaded but never sent with a question
    except Exception as err:
        store.log("files", f"could not clean up: {err}")
    store.log("started", f"model {config.OPENAI_MODEL}, AI {'on' if config.AI_ON else 'OFF'}, "
                         f"emails {'linked' if config.EMAIL_ON else 'not linked'}")
    yield


app = FastAPI(title="Legal Advisor", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def gate(request: Request, call_next):
    path = request.url.path
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        return JSONResponse({"detail": "Refused (missing app header)."}, status_code=403)
    is_admin = path.startswith("/api/admin/")  # the system manager's own login, checked by each of these
    if path not in PUBLIC and not is_admin and not token_ok(request.cookies.get(COOKIE)):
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
    response.set_cookie(COOKIE, make_token(), max_age=config.LOGIN_DAYS * 86400, httponly=True, samesite="lax",
                        secure=_https(request), path="/")
    return response


@app.get("/login")
def login_page(request: Request):
    if _hub_on() and not token_ok(request.cookies.get(COOKIE)):
        return RedirectResponse(_login_page_url(), status_code=303)   # his one login is the hub's
    if token_ok(request.cookies.get(COOKIE)):
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC / "login.html", headers={"Cache-Control": "no-store"})


class LoginIn(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=500)


@app.post("/api/login")
def login(data: LoginIn, request: Request):
    ip, now = _ip(request), time.time()
    if not (config.APP_USERNAME and config.APP_PASSWORD):
        raise HTTPException(503, "Login is not set up: put APP_USERNAME and APP_PASSWORD in .env "
                                 "(or Render -> Environment) and restart.")
    with _WRONG["lock"]:
        tries = [t for t in _WRONG["tries"].get(ip, []) if now - t < 900]
        _WRONG["tries"][ip] = tries
    if len(tries) >= config.LOGIN_MAX_WRONG:
        raise HTTPException(429, "Too many wrong passwords. Wait 15 minutes, then try again.")
    ok_user = hmac.compare_digest(data.username.strip().lower().encode(), config.APP_USERNAME.lower().encode())
    ok_pass = hmac.compare_digest(data.password.encode(), config.APP_PASSWORD.encode())
    if not (ok_user and ok_pass):
        with _WRONG["lock"]:
            _WRONG["tries"].setdefault(ip, []).append(now)
            count = len(_WRONG["tries"][ip])
        store.log("login failed", f"wrong user name or password ({count} in 15 min)", ip)
        time.sleep(0.7)
        raise HTTPException(401, "Wrong user name or password.")
    with _WRONG["lock"]:
        _WRONG["tries"].pop(ip, None)
    store.log("login", f"logged in for {config.LOGIN_DAYS} days", ip)
    response = JSONResponse({"ok": True})
    response.set_cookie(COOKIE, make_token(), max_age=config.LOGIN_DAYS * 86400, httponly=True, samesite="lax",
                        secure=_https(request), path="/")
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
    return {"user": config.APP_USERNAME, "hub": config.HUB_URL, "owner": config.OWNER_NAME, "model": config.OPENAI_MODEL,
            "ai_on": config.AI_ON, "web_default": config.WEB_SEARCH, "login_days": config.LOGIN_DAYS,
            "library": library.stats(), "emails": emails.status(), "meaning": vectors.status()["docs"] > 0}


# --- asking ---------------------------------------------------------------------------------
class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=12000)
    chat_id: int | None = None
    web: bool | None = None
    attachments: list[int] = Field(default_factory=list, max_length=uploads.MAX_FILES)


def _sse(event):
    return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"


@app.post("/api/ask")
def ask(data: AskIn, request: Request):
    if not config.AI_ON:
        raise HTTPException(400, "AI is off: put OPENAI_API_KEY in .env (or Render -> Environment) and restart.")
    if not library.available():
        raise HTTPException(400, "There is no legal database yet: run python app.py copy-db, or upload it in Settings.")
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
    store.add_message(chat_id, "user", question, meta={"attachments": [u["id"] for u in files]} if files else None)
    store.log("question", question.replace("\n", " ")[:300] + (f" (+{len(files)} files)" if files else ""), _ip(request))
    web = config.WEB_SEARCH if data.web is None else data.web

    def events():
        yield _sse({"type": "chat", "chat_id": chat_id})
        partial, saved, steps = "", False, []
        try:
            for event in advisor.answer(question, past, web, files, chat_id):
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
            raise HTTPException(413, f"The file is too big: the most is {config.UPLOAD_MAX_MB} MB.")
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
    return {"folders": library.folders(), "stats": library.stats(), "can_upload": config.EMAIL_ON}


# --- papers Dr. Aziz uploads (kept and read in the email assistant's legal archive) -----------------------------
@app.get("/api/papers")
def papers_list():
    return {"documents": newpapers.documents(fresh=True), "can_upload": config.EMAIL_ON}


@app.post("/api/papers")
async def papers_upload(request: Request):
    """One file as the raw body; its name in X-File-Name and the folder (optional) in X-Folder, URL-encoded."""
    if not config.EMAIL_ON:
        raise HTTPException(400, "Uploading needs the email assistant: set EMAIL_API_URL and EMAIL_API_KEY in .env.")
    name = Path(unquote(request.headers.get("x-file-name", "")).replace("\\", "/")).name.strip()[:200]
    folder = unquote(request.headers.get("x-folder", "")).strip()[:150]
    if not name:
        raise HTTPException(400, "The file has no name.")
    if uploads.NEVER.search(name):
        raise HTTPException(400, "Identity documents and password files are never read or sent to the AI (by their name).")
    # any size: written to the disk here, then streamed on to the email assistant (never all in memory)
    tmp_dir = config.DATA_DIR / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"paper_{int(time.time() * 1000)}_{threading.get_ident()}.part"
    size = 0
    try:
        with open(tmp, "wb") as fh:
            async for piece in request.stream():
                size += len(piece)
                fh.write(piece)
        if not size:
            raise HTTPException(400, "The file is empty.")
        try:
            info = await run_in_threadpool(newpapers.upload, name, tmp, folder)
        except newpapers.PaperError as err:
            raise HTTPException(502, str(err))
    finally:
        tmp.unlink(missing_ok=True)
    store.log("paper uploaded", f"{name} ({max(1, size // 1024)} KB) -> {info.get('folder', '')}"
              + (" (already there)" if info.get("duplicate") else ""), _ip(request))
    return info


@app.post("/api/papers/{file_id}/keep")
def papers_keep(file_id: int, request: Request):
    """He keeps a paper the AI thought was not a legal one: the AI uses it from now on."""
    try:
        info = newpapers.keep(file_id)
    except newpapers.PaperError as err:
        raise HTTPException(404 if "not found" in str(err).lower() else 502, str(err))
    store.log("paper kept", f"D{file_id} {info.get('name', '')} (the AI thought it was not legal)", _ip(request))
    return info


@app.delete("/api/papers/{file_id}")
def papers_delete(file_id: int, request: Request):
    if not newpapers.is_remote(file_id):
        raise HTTPException(400, "Only papers uploaded here can be removed (the lawyer folder's papers stay).")
    try:
        info = newpapers.delete(file_id)
    except newpapers.PaperError as err:
        raise HTTPException(404 if "not found" in str(err).lower() else 502, str(err))
    store.log("paper removed", f"D{file_id} {info.get('name', '')}", _ip(request))
    return info


@app.get("/api/library/files")
def library_files(folder: str):
    return {"files": _library_call(library.files_in, folder)}


@app.get("/api/search")
def quick_search(q: str, folder: str = ""):
    """Keyword search for the Library page (no AI, no cost)."""
    return {"hits": _library_call(library.search, q, folder or None, 20, meaning=False)}


@app.get("/api/parts/{file_id}/{no}")
def view_part(file_id: int, no: int):
    p = _library_call(library.part, file_id, no)
    if p is None:
        raise HTTPException(404, "This page does not exist (or is never shown).")
    return p


@app.get("/api/files/{file_id}/first")
def first_part(file_id: int):
    info = _library_call(library.read, file_id, None, 1)
    for p in info.get("parts", []):
        if "note" not in p:
            return {"ref": p["ref"]}
    raise HTTPException(404, info.get("note") or info.get("error") or "This file has no readable page.")


@app.get("/api/original/{file_id}")
def original(file_id: int, request: Request):
    if newpapers.is_remote(file_id):  # an uploaded paper: from the email assistant
        try:
            found = newpapers.file(file_id)
        except newpapers.PaperError as err:
            raise HTTPException(502, str(err))
        if not found:
            raise HTTPException(404, "This paper is not there any more.")
        name, upstream = found
        store.log("original opened", name, _ip(request))
        kind = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(
            Path(name).suffix.lower(), "application/octet-stream")

        def body():
            try:
                yield from upstream.iter_bytes()
            finally:
                upstream.close()

        disposition = "inline" if kind != "application/octet-stream" else "attachment"
        return StreamingResponse(body(), media_type=kind, headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''" + quote(name), "Content-Security-Policy": "sandbox"})
    path = _library_call(library.original_path, file_id)
    if path is None:
        raise HTTPException(404, "The original file is not on this computer.")
    store.log("original opened", path.name, _ip(request))
    kind = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(
        path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=kind, filename=path.name,
                        content_disposition_type="inline" if kind != "application/octet-stream" else "attachment",
                        headers={"Content-Security-Policy": "sandbox"})


# --- emails ---------------------------------------------------------------------------------
def _email_call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except emails.EmailError as err:
        raise HTTPException(502, str(err))


@app.get("/api/emails")
def email_list(q: str = "", group: str = "", offset: int = 0):
    status = emails.status()
    if not status["available"]:
        return {"emails": [], "total": 0, "next_offset": None, "status": status}
    return dict(_email_call(emails.page, q, group or None, offset), status=status)


@app.get("/api/emails/{email_id}")
def email_one(email_id: int):
    """One email for the drawer: no scanned page is read here (that costs; the AI and the button do it)."""
    e = _email_call(emails.read, email_id, 0)
    if e is None:
        raise HTTPException(404, "This email is not here.")
    return e


@app.get("/api/emails/{email_id}/attachments/{attachment_no}/text")
def email_attachment_text(email_id: int, attachment_no: int, request: Request, parts: str = ""):
    """The attachment page by page; its scanned pages are read now (OCR, a small cost, once)."""
    a = _email_call(emails.read_attachment, email_id, attachment_no, parts or None)
    if a is None:
        raise HTTPException(404, "This attachment is not here.")
    store.log("attachment read", f"E{email_id} #{attachment_no} {a.get('name', '')}", _ip(request))
    return a


@app.get("/api/emails/{email_id}/attachments/{attachment_no}")
def email_attachment(email_id: int, attachment_no: int, request: Request):
    found = _email_call(emails.attachment, email_id, attachment_no)
    if not found:
        raise HTTPException(404, "This attachment is not here.")
    name, upstream = found
    store.log("attachment opened", name, _ip(request))

    def body():
        try:
            yield from upstream.iter_bytes()
        finally:
            upstream.close()

    return StreamingResponse(body(), media_type="application/octet-stream",
                             headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name),
                                      "Content-Security-Policy": "sandbox"})


@app.post("/api/emails/sync")
def email_sync(request: Request):
    """Asks the email assistant to put its newest ⚖️ / 🏛️ emails into the archive now."""
    if not config.EMAIL_ON:
        raise HTTPException(400, "The email link is off: set EMAIL_API_URL and EMAIL_API_KEY in .env.")
    status = emails.refresh()
    store.log("emails", "updated by hand", _ip(request))
    return {"started": True, "status": status}


# --- settings -------------------------------------------------------------------------------
@app.get("/api/settings")
def settings():
    return {"library": library.stats(), "emails": emails.status(), "meaning": vectors.status(),
            "usage": store.usage_totals(), "activity": store.activity(150),
            "setup": {"model": config.OPENAI_MODEL, "reasoning": config.OPENAI_REASONING_EFFORT,
                      "web_search": config.WEB_SEARCH, "ai_on": config.AI_ON, "login_days": config.LOGIN_DAYS,
                      "originals": config.LEGAL_FILES_DIR.is_dir(), "data_dir": str(config.DATA_DIR),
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


# ============================================================================================
# /admin: the system manager - upload a newer legal.db (from legal_ingest.py), see the disk.
# Its own login (ADMIN_USERNAME / ADMIN_PASSWORD), different from Dr. Aziz's; it lasts ADMIN_HOURS.
# ============================================================================================
def _admin_stamp():
    return hmac.new(_secret(), f"admin\x00{config.ADMIN_USERNAME}\x00{config.ADMIN_PASSWORD}".encode(),
                    hashlib.sha256).hexdigest()[:16]


def _admin_token():
    payload = f"{int(time.time() + config.ADMIN_HOURS * 3600)}.{_admin_stamp()}"
    return payload + "." + hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()


def admin_ok(request):
    if not config.ADMIN_ON:
        return False
    try:
        expires, stamp, sig = (request.cookies.get(ADMIN_COOKIE) or "").split(".")
        good = hmac.new(_secret(), f"{expires}.{stamp}".encode(), hashlib.sha256).hexdigest()
        return (hmac.compare_digest(sig, good) and hmac.compare_digest(stamp, _admin_stamp())
                and int(expires) > time.time())
    except (ValueError, TypeError):
        return False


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
    ip, now = _ip(request), time.time()
    with _WRONG["lock"]:
        tries = [t for t in _WRONG["tries"].get(ip, []) if now - t < 900]
        _WRONG["tries"][ip] = tries
    if len(tries) >= config.LOGIN_MAX_WRONG:
        raise HTTPException(429, "Too many wrong passwords. Wait 15 minutes, then try again.")
    ok_user = hmac.compare_digest(data.username.strip().lower().encode(), config.ADMIN_USERNAME.lower().encode())
    ok_pass = hmac.compare_digest(data.password.encode(), config.ADMIN_PASSWORD.encode())
    if not (ok_user and ok_pass):
        with _WRONG["lock"]:
            _WRONG["tries"].setdefault(ip, []).append(now)
        store.log("admin login failed", "wrong user name or password", ip)
        time.sleep(0.7)
        raise HTTPException(401, "Wrong user name or password.")
    with _WRONG["lock"]:
        _WRONG["tries"].pop(ip, None)
    store.log("admin login", f"for {config.ADMIN_HOURS} hours", ip)
    response = JSONResponse({"ok": True})
    response.set_cookie(ADMIN_COOKIE, _admin_token(), max_age=config.ADMIN_HOURS * 3600, httponly=True,
                        samesite="strict", secure=_https(request), path="/")
    return response


@app.post("/api/admin/logout")
def admin_logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(ADMIN_COOKIE, path="/")
    return response


def _size(path):
    path = Path(path)
    if path.is_file():
        return path.stat().st_size
    total = 0
    for f in path.rglob("*") if path.is_dir() else []:
        try:
            total += f.stat().st_size if f.is_file() else 0
        except OSError:
            pass
    return total


def _db_size(path):
    return sum(_size(Path(str(path) + x)) for x in ("", "-wal", "-shm"))


@app.get("/api/admin/space")
def admin_space(request: Request):
    """What this agent keeps on the disk, and the disk's free room."""
    _need_admin(request)
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    disk = shutil.disk_usage(config.DATA_DIR)
    stats = library.stats()
    with store.db() as con:
        chats = con.execute("SELECT COUNT(*) FROM chats").fetchone()[0]
    rows = [
        {"key": "legal", "what": "⚖️ His legal papers (legal.db, from legal_ingest.py on the PC)",
         "bytes": _db_size(config.LEGAL_DB), "detail": f"{stats.get('files', 0)} files, {stats.get('parts', 0)} pages"},
        {"key": "app", "what": "💬 Chats, emails read, meaning search, activity log (app.db)",
         "bytes": _db_size(config.APP_DB), "detail": f"{chats} chats"},
        {"key": "attached", "what": "📎 Files attached to questions", "bytes": _size(uploads.folder()), "detail": ""},
        {"key": "tmp", "what": "⏳ Uploads in progress", "bytes": _size(config.DATA_DIR / "tmp"), "detail": ""},
    ]
    known = sum(r["bytes"] for r in rows)
    total = _size(config.DATA_DIR)
    rows.append({"key": "other", "what": "Other files in the data folder", "bytes": max(0, total - known), "detail": ""})
    return {"rows": rows, "agent_total": total, "disk_total": disk.total, "disk_used": disk.used, "disk_free": disk.free,
            "data_dir": str(config.DATA_DIR), "on_render": config.ON_RENDER,
            "library": stats, "max_mb": config.MAX_DB_UPLOAD_MB}


@app.put("/api/admin/legal-db")
async def admin_upload_legal_db(request: Request):
    """/admin: a newer legal.db (or legal.db.gz) from legal_ingest.py, as the raw request body. Checked before it
    replaces the old one; chats, emails and his uploaded papers stay."""
    _need_admin(request)
    limit = config.MAX_DB_UPLOAD_MB * 1024 * 1024
    folder = config.DATA_DIR / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"legal_{int(time.time() * 1000)}.upload"
    size = 0
    try:
        with open(tmp, "wb") as fh:
            async for piece in request.stream():
                size += len(piece)
                if size > limit:
                    raise HTTPException(413, f"Too big: the most is {config.MAX_DB_UPLOAD_MB} MB (MAX_DB_UPLOAD_MB).")
                fh.write(piece)
        try:
            counts = await run_in_threadpool(library.copy_db, tmp)
        except ValueError as err:
            raise HTTPException(400, str(err))
    finally:
        tmp.unlink(missing_ok=True)
    store.log("database", f"new legal.db uploaded in /admin: {counts['files']} files, {counts['parts']} pages",
              _ip(request))
    return {"ok": True, "counts": counts, "library": library.stats()}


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

        if not (config.APP_USERNAME and config.APP_PASSWORD):
            print("! APP_USERNAME / APP_PASSWORD are not set in .env: nobody can log in until they are.")
        if not config.SECRET_KEY:
            print("! SECRET_KEY is not set: logins use a key made from the password. Run: python app.py new-secret")
        url = f"http://{'127.0.0.1' if config.HOST in ('0.0.0.0', '') else config.HOST}:{config.PORT}"
        print(f"Legal Advisor: {url}  (model {config.OPENAI_MODEL}, AI {'on' if config.AI_ON else 'OFF'})")
        if config.OPEN_BROWSER:
            threading.Timer(1.5, lambda: webbrowser.open(url)).start()
        uvicorn.run(app, host=config.HOST, port=config.PORT, proxy_headers=True,
                    forwarded_allow_ips="*" if config.ON_RENDER else "127.0.0.1", log_level="info")
    elif command == "copy-db":
        src = Path(sys.argv[2]) if len(sys.argv) > 2 else config.INGEST_DB
        print(f"Copying {src}\n     to {config.LEGAL_DB} ...")
        counts = library.copy_db(src)
        store.log("database", f"copied from {src.name}: {counts['files']} files, {counts['parts']} pages")
        print(f"Done: {counts['files']} files, {counts['parts']} readable pages"
              + (f", {counts['waiting']} pages still waiting in legal_ingest.py" if counts["waiting"] else "") + ".")
    elif command == "vectors":
        if not config.AI_ON:
            sys.exit("Set OPENAI_API_KEY in .env first.")
        p = vectors.plan()
        print(f"Meaning search: {p['have']} pieces have vectors; {len(p['todo'])} to make, {len(p['stale'])} old to remove.")
        if not p["todo"]:
            vectors.build()
            print("Nothing to send.")
            return
        print(f"This sends the English text of the papers (and the legal emails) to OpenAI ({config.EMBED_MODEL}):"
              f" about {p['tokens']:,} tokens = about ${p['cost']:.2f}.")
        if "--yes" not in sys.argv and not _ask_yes("Has Dr. Aziz agreed, and do you want to start?"):
            sys.exit("Stopped. Nothing was sent.")
        result = vectors.build(lambda d, t, c: print(f"  {d}/{t} pieces, ${c:.4f}", end="\r"))
        print(f"\nDone: {result['made']} pieces, {result['removed']} removed, ${result['cost']:.4f}.")
    elif command == "sync-emails":
        print(json.dumps(emails.refresh(), indent=1, ensure_ascii=False))
    elif command == "new-secret":
        import secrets

        print("SECRET_KEY=" + secrets.token_urlsafe(48))
        print("(Put this line in .env and in Render -> Environment. Changing it logs out every device.)")
    elif command == "check":
        rows = [("Login", "set" if config.APP_USERNAME and config.APP_PASSWORD else "MISSING (APP_USERNAME / APP_PASSWORD)"),
                ("SECRET_KEY", "set" if config.SECRET_KEY else "missing (python app.py new-secret)"),
                ("OpenAI", f"key set, model {config.OPENAI_MODEL}, thinking {config.OPENAI_REASONING_EFFORT}"
                 if config.AI_ON else "MISSING (OPENAI_API_KEY)"),
                ("Web search", "on" if config.WEB_SEARCH else "off"),
                ("Legal database", f"{library.stats()['files']} files, {library.stats()['parts']} pages"
                 if library.available() else f"MISSING ({config.LEGAL_DB}) - python app.py copy-db"),
                ("Original files", str(config.LEGAL_FILES_DIR) if config.LEGAL_FILES_DIR.is_dir() else "not here (only text)"),
                ("Emails", (lambda s: f"{s['total']:,} legal emails in the archive at {config.EMAIL_API_URL}"
                            if s["available"] else f"linked to {config.EMAIL_API_URL}, but: {s['error']}")(emails.status())
                 if config.EMAIL_ON else "not linked (EMAIL_API_URL / EMAIL_API_KEY)"),
                ("Meaning search", f"{vectors.status()['docs']} page pieces, {vectors.status()['emails']} email pieces"),
                ("Data folder", str(config.DATA_DIR))]
        for name, value in rows:
            print(f"{name:16} {value}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
