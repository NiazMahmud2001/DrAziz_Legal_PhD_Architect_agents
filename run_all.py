"""Runs Dr. Aziz Agents as ONE service (Render: one web service, one disk):

    the hub          on PORT (the public address): his login and the cards; it forwards /legal and /phd
    legal/ (agent)   inside only, 127.0.0.1:8101, data in DATA_DIR/legal
    phd/   (agent)   inside only, 127.0.0.1:8102, data in DATA_DIR/phd

Every agent gets the same settings as the hub (OPENAI_API_KEY, ADMIN_USERNAME ...), plus its own:
  * HOST / PORT (inside), DATA_DIR (its own folder on the disk), HUB_URL=/hub and its SSO_SECRET (made here from
    SECRET_KEY - nothing to set by hand);
  * any setting written LEGAL__NAME or PHD__NAME (two underscores) is given to that agent only as NAME,
    e.g. PHD__OPENAI_REASONING_EFFORT=low.
An agent that stops is started again. Ctrl+C (or Render stopping the service) stops them all.

    python run_all.py
"""
import atexit
import hashlib
import hmac
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_INNER = int(os.environ.get("AGENT_PORT_BASE") or 8100)  # the agents' inside ports: 8101, 8102 (tests use others)
AGENTS = {"legal": {"dir": HERE / "legal", "port": _INNER + 1, "url": "/legal"},
          "phd": {"dir": HERE / "phd", "port": _INNER + 2, "url": "/phd"}}
_PROCS, _STOP = {}, threading.Event()


def _base_secret():
    from dotenv import load_dotenv

    if not os.environ.get("NO_DOTENV"):              # tests set NO_DOTENV=1: they never read the real .env
        load_dotenv(HERE / ".env")                    # the ONE .env: the hub's and (via run_all) every agent's
    key = (os.environ.get("SECRET_KEY") or "").strip()
    return key or secrets.token_hex(32)   # no SECRET_KEY: a new one each start (then the agents' links still match)


def sso_secret(base, key):
    return hmac.new(base.encode(), f"sso|{key}".encode(), hashlib.sha256).hexdigest()


def child_env(key, base, data_root):
    env = dict(os.environ)
    prefix = key.upper() + "__"
    for k, v in os.environ.items():
        if k.startswith(prefix) and v.strip():       # an empty LEGAL__X / PHD__X does not wipe the shared X
            env[k[len(prefix):]] = v
    env.update({"HOST": "127.0.0.1", "PORT": str(AGENTS[key]["port"]), "OPEN_BROWSER": "false",
                "HUB_URL": "/hub", "SSO_SECRET": sso_secret(base, key), "PYTHONIOENCODING": "utf-8",
                "DATA_DIR": env.get(prefix + "DATA_DIR") or str(data_root / key)})
    return env


def start(key, env):
    a = AGENTS[key]
    print(f"[run_all] starting {key} on 127.0.0.1:{a['port']} (data: {env['DATA_DIR']})", flush=True)
    env = dict(env, RUN_ALL_PID=str(os.getpid()))
    return subprocess.Popen([sys.executable, str(HERE / "run_all.py"), "--child", key], cwd=str(a["dir"]), env=env)


def _parent_watch(pid):
    """In an agent: if run_all.py is gone (killed, crashed), the agent stops too - no agent is left running alone."""
    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if handle:
            ctypes.windll.kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        os._exit(0)
    while True:
        if os.getppid() != pid:
            os._exit(0)
        time.sleep(2)


def run_child(key):
    """python run_all.py --child <key>: runs that agent's app.py here, watched by its parent."""
    import runpy

    threading.Thread(target=_parent_watch, args=(int(os.environ["RUN_ALL_PID"]),), daemon=True).start()
    folder = AGENTS[key]["dir"]
    os.chdir(folder)
    sys.path.insert(0, str(folder))
    sys.argv = ["app.py"]
    runpy.run_path(str(folder / "app.py"), run_name="__main__")


def watch(envs):
    """An agent that stopped is started again (not more than once a minute each)."""
    last = {k: time.time() for k in _PROCS}
    while not _STOP.wait(5):
        for key, proc in list(_PROCS.items()):
            if proc.poll() is not None and time.time() - last[key] > 60:
                print(f"[run_all] {key} stopped (code {proc.returncode}) - starting it again", flush=True)
                _PROCS[key] = start(key, envs[key])
                last[key] = time.time()


def stop_all(*_args):
    _STOP.set()
    for proc in _PROCS.values():
        if proc.poll() is None:
            proc.terminate()
    for proc in _PROCS.values():
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    base = _base_secret()
    data_root = Path((os.environ.get("DATA_DIR") or "").strip() or HERE / "data")
    data_root.mkdir(parents=True, exist_ok=True)
    envs = {}
    for key, a in AGENTS.items():
        if not (a["dir"] / "app.py").is_file():
            print(f"[run_all] {key}: no {a['dir']}\\app.py - left out", flush=True)
            continue
        envs[key] = child_env(key, base, data_root)
        _PROCS[key] = start(key, envs[key])
        os.environ[f"{key.upper()}_URL"] = a["url"]                  # the hub forwards it ...
        os.environ[f"{key.upper()}_PORT"] = str(a["port"])           # ... to this inside port
        os.environ[f"{key.upper()}_SSO_SECRET"] = sso_secret(base, key)
    os.environ.setdefault("SECRET_KEY", base)
    atexit.register(stop_all)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, lambda *a: (stop_all(), sys.exit(0)))
    threading.Thread(target=watch, args=(envs,), daemon=True).start()

    sys.path.insert(0, str(HERE))
    import uvicorn

    import app as hub
    import config

    url = f"http://{'127.0.0.1' if config.HOST in ('0.0.0.0', '') else config.HOST}:{config.PORT}"
    print(f"[run_all] Dr. Aziz Agents: {url}   (Legal: {url}/legal/   PhD: {url}/phd/   "
          f"admin: {url}/legal/admin  {url}/phd/admin)", flush=True)
    if not config.LOGIN_ON:
        print("[run_all] ! HUB_USERNAME / HUB_PASSWORD are not set: nobody can log in until they are.", flush=True)
    if config.OPEN_BROWSER:
        import webbrowser
        threading.Timer(3, lambda: webbrowser.open(url)).start()
    try:
        uvicorn.run(hub.app, host=config.HOST, port=config.PORT, proxy_headers=True,
                    forwarded_allow_ips="*" if config.ON_RENDER else "127.0.0.1", log_level="info")
    finally:
        stop_all()


def run_command(key, args):
    """python run_all.py phd copy-db : one command of an agent (its app.py), with the settings from the ONE .env -
    e.g. copy-db takes the PhD databases from PHD__INGEST_DIR (Other Code\\data) into this app's data\\phd."""
    base = _base_secret()
    data_root = Path((os.environ.get("DATA_DIR") or "").strip() or HERE / "data")
    env = child_env(key, base, data_root)
    return subprocess.call([sys.executable, "app.py", *args], cwd=str(AGENTS[key]["dir"]), env=env)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        run_child(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] in AGENTS:
        if len(sys.argv) == 2:
            sys.exit(f"Which command? e.g.  python run_all.py {sys.argv[1]} check")
        sys.exit(run_command(sys.argv[1], sys.argv[2:]))
    elif len(sys.argv) >= 2:
        sys.exit(f"Unknown: {sys.argv[1]}. Run everything:  python run_all.py   - or one agent's command:  "
                 f"python run_all.py phd copy-db   /   python run_all.py legal check")
    else:
        main()
