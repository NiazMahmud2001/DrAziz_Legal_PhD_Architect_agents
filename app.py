"""Dr. Aziz Agents - one address for his agents (Legal Advisor, PhD & Digital Identity, Architect) and ONE login.

    /                the hub: his login (the device stays logged in for LOGIN_DAYS, about 6 months) and the cards
    /legal/ ...      forwarded to the Legal agent  (run_all.py runs it inside, on 127.0.0.1)
    /phd/ ...        forwarded to the PhD & Digital Identity agent (its /phd/admin too)
    /architect/ ...  later

A click on a card goes to /hub/go/<agent>: the hub makes a one-time link (/<agent>/sso?t=...) signed with the secret
it shares with that agent; it works once, for 60 seconds; the agent logs this device in for its own 6 months.
An agent that is not logged in sends him back to /hub/go/<agent>, so he only ever sees the hub's login.

    python run_all.py          the whole thing (hub + agents)  - this is what Render runs
    python app.py new-secret   a SECRET_KEY for .env
    python app.py check        what is set up
"""
import base64
import hashlib
import hmac
import json
import secrets
import sys
import threading
import time

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

import config

STATIC = config.HERE / "static"
COOKIE = "dr_aziz_agents_login"
CSRF_HEADER, CSRF_VALUE = "x-requested-with", "dr-aziz-agents"
PUBLIC = {"/login", "/api/login", "/healthz", "/static/style.css", "/static/login.js", "/static/icon.svg"}
PREFIXES = tuple(f"/{a['key']}" for a in config.AGENTS)        # forwarded to the agents (they log in themselves)


# ---------------------------------------------------------------- the login (signed cookie, about 6 months)
def _secret():
    return (config.SECRET_KEY or f"dr-aziz-agents|{config.HUB_USERNAME}|{config.HUB_PASSWORD}").encode()


def _stamp():
    """Changes when the user name or password changes: then every device logs in again."""
    return hmac.new(_secret(), f"{config.HUB_USERNAME}\x00{config.HUB_PASSWORD}".encode(), hashlib.sha256).hexdigest()[:16]


def make_token():
    payload = f"{int(time.time() + config.LOGIN_DAYS * 86400)}.{_stamp()}"
    return payload + "." + hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()


def token_ok(token):
    try:
        expires, stamp, sig = (token or "").split(".")
        good = hmac.new(_secret(), f"{expires}.{stamp}".encode(), hashlib.sha256).hexdigest()
        return (config.LOGIN_ON and hmac.compare_digest(sig, good) and hmac.compare_digest(stamp, _stamp())
                and int(expires) > time.time())
    except (ValueError, TypeError):
        return False


_WRONG = {"tries": {}, "lock": threading.Lock()}


def _ip(request):
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else "") or (request.client.host if request.client else "") or "?"


def _https(request):
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "") == "https"


# ---------------------------------------------------------------- the one-time link into an agent
def sso_link(agent, user):
    """{agent}/sso?t=<payload>.<signature>: who, which agent, until when, a one-time number."""
    payload = json.dumps({"a": agent["key"], "u": user, "e": int(time.time()) + config.SSO_SECONDS,
                          "n": secrets.token_urlsafe(12)}, separators=(",", ":"))
    body = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    sig = hmac.new(agent["secret"].encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{agent['url']}/sso?t={body}.{sig}"


def _agent(key):
    return next((a for a in config.AGENTS if a["key"] == key), None)


def _ready(agent):
    return bool(agent and agent["url"] and agent["secret"])


# ---------------------------------------------------------------- the app
app = FastAPI(title="Dr. Aziz Agents", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _forwarded(path):
    return any(path == p or path.startswith(p + "/") for p in PREFIXES)


@app.middleware("http")
async def gate(request: Request, call_next):
    path = request.url.path
    if _forwarded(path):                       # the agents check their own login and app header
        return await call_next(request)
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        return JSONResponse({"detail": "Refused (missing app header)."}, status_code=403)
    if path not in PUBLIC and not token_ok(request.cookies.get(COOKIE)):
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Please log in."}, status_code=401)
        go = path if path.startswith(("/go/", "/hub/go/")) else ""
        return RedirectResponse("/login" + (f"?next={go}" if go else ""), status_code=303)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"         # the one-time link never leaks to other sites
    response.headers["X-Frame-Options"] = "DENY"
    response.headers.setdefault("Content-Security-Policy",
                                "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/login")
def login_page(request: Request):
    if token_ok(request.cookies.get(COOKIE)):
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC / "login.html")


class LoginIn(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=500)


@app.post("/api/login")
def login(data: LoginIn, request: Request):
    if not config.LOGIN_ON:
        raise HTTPException(503, "The login is not set up: put HUB_USERNAME and HUB_PASSWORD in .env "
                                 "(or Render -> Environment) and restart.")
    ip, now = _ip(request), time.time()
    with _WRONG["lock"]:
        tries = [t for t in _WRONG["tries"].get(ip, []) if now - t < 900]
        _WRONG["tries"][ip] = tries
    if len(tries) >= config.LOGIN_MAX_WRONG:
        raise HTTPException(429, "Too many wrong passwords. Wait 15 minutes, then try again.")
    ok_user = hmac.compare_digest(data.username.strip().lower().encode(), config.HUB_USERNAME.lower().encode())
    ok_pass = hmac.compare_digest(data.password.encode(), config.HUB_PASSWORD.encode())
    if not (ok_user and ok_pass):
        with _WRONG["lock"]:
            _WRONG["tries"].setdefault(ip, []).append(now)
        time.sleep(0.7)
        raise HTTPException(401, "Wrong user name or password.")
    with _WRONG["lock"]:
        _WRONG["tries"].pop(ip, None)
    response = JSONResponse({"ok": True})
    response.set_cookie(COOKIE, make_token(), max_age=config.LOGIN_DAYS * 86400, httponly=True, samesite="lax",
                        secure=_https(request), path="/")
    return response


@app.post("/api/logout")
def logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE, path="/")
    return response


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/hub")
def hub_bare():
    return RedirectResponse("/hub/", status_code=307)


@app.get("/hub/")
def hub_index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/me")
def me():
    return {"owner": config.OWNER_NAME, "login_days": config.LOGIN_DAYS,
            "agents": [{"key": a["key"], "name": a["name"], "name_ar": a["name_ar"], "about": a["about"],
                        "icon": a["icon"], "ready": _ready(a), "links": a.get("links") or []} for a in config.AGENTS]}


@app.get("/go/{key}")
@app.get("/hub/go/{key}")
def go(key: str):
    """Into an agent, already logged in (a fresh one-time link)."""
    agent = _agent(key)
    if agent is None:
        raise HTTPException(404, "No such agent.")
    if not _ready(agent):
        return RedirectResponse("/?soon=" + key, status_code=303)
    return RedirectResponse(sso_link(agent, config.HUB_USERNAME), status_code=303)


# ---------------------------------------------------------------- forwarding /legal/... and /phd/... to the agents
_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "trailers",
        "transfer-encoding", "upgrade", "host"}
_CLIENT = {}


def _client():
    """One connection pool to the agents. It must NEVER keep cookies: each visitor's own cookies go through as they
    are (a kept cookie would let the next visitor in with somebody else's login)."""
    if "c" not in _CLIENT:  # no time limit on reading: answers stream, uploads and downloads can be big
        import http.cookiejar

        never = http.cookiejar.CookieJar(policy=http.cookiejar.DefaultCookiePolicy(allowed_domains=[]))
        _CLIENT["c"] = httpx.AsyncClient(timeout=httpx.Timeout(connect=10.0, read=None, write=None, pool=None),
                                         follow_redirects=False, cookies=never)
    return _CLIENT["c"]


def _starting(agent):
    return HTMLResponse(f"<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=5>"
                        f"<title>Starting</title><p style='font:16px system-ui;padding:40px;text-align:center'>"
                        f"{agent['name']} is starting… this page tries again in a few seconds.</p>", status_code=503)


async def forward(request: Request):
    key = request.url.path.split("/")[1]
    agent = _agent(key)
    if not agent or not agent["port"]:
        raise HTTPException(404, "This agent is not here yet.")
    prefix = f"/{key}"
    rest = request.url.path[len(prefix):]
    if rest == "":                                       # /phd -> /phd/ (its pages use relative links)
        return RedirectResponse(prefix + "/" + (f"?{request.url.query}" if request.url.query else ""), status_code=307)
    url = f"http://127.0.0.1:{agent['port']}{rest}" + (f"?{request.url.query}" if request.url.query else "")
    headers = [(k, v) for k, v in request.headers.items() if k.lower() not in _HOP and k.lower() != "content-length"]
    client_ip = request.client.host if request.client else ""
    fwd = request.headers.get("x-forwarded-for")
    headers = [(k, v) for k, v in headers if k.lower() not in ("x-forwarded-for", "x-forwarded-proto", "x-forwarded-prefix")]
    headers += [("x-forwarded-for", f"{fwd}, {client_ip}" if fwd else client_ip),
                ("x-forwarded-proto", request.headers.get("x-forwarded-proto") or request.url.scheme),
                ("x-forwarded-prefix", prefix)]
    body = request.stream() if request.method not in ("GET", "HEAD", "OPTIONS") else None
    req = _client().build_request(request.method, url, headers=headers, content=body)
    try:
        resp = await _client().send(req, stream=True)
    except (httpx.ConnectError, httpx.RemoteProtocolError):
        return _starting(agent)
    finally:
        _client().cookies.clear()                       # belt and braces: nothing is ever kept
    out = []
    for k, v in resp.headers.multi_items():
        lk = k.lower()
        if lk in _HOP:
            continue
        if lk == "location" and v.startswith("/") and not v.startswith("//") \
                and not v.startswith(prefix + "/") and not v.startswith("/hub"):
            v = prefix + v                               # the agent's own pages live under its prefix here
        out.append((lk.encode("latin-1"), v.encode("latin-1")))
    response = StreamingResponse(resp.aiter_raw(), status_code=resp.status_code, background=BackgroundTask(resp.aclose))
    response.raw_headers = out
    return response


for _a in config.AGENTS:
    app.add_api_route(f"/{_a['key']}", forward, methods=["GET", "HEAD"], include_in_schema=False)
    app.add_api_route(f"/{_a['key']}/{{path:path}}", forward, include_in_schema=False,
                      methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    command = sys.argv[1] if len(sys.argv) > 1 else "help"
    if command == "new-secret":
        print("SECRET_KEY=" + secrets.token_urlsafe(48))
        print("(Put this line in .env and in Render -> Environment. Changing it logs out every device.)")
    elif command == "check":
        print(f"{'Login':16} {'set' if config.LOGIN_ON else 'MISSING (HUB_USERNAME / HUB_PASSWORD)'}")
        print(f"{'SECRET_KEY':16} {'set' if config.SECRET_KEY else 'missing (python app.py new-secret)'}")
        for a in config.AGENTS:
            print(f"{a['name'][:16]:16} {'ready' if _ready(a) else 'not set up here (run_all.py sets it up)'}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
