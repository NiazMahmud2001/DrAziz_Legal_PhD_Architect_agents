"""Settings of "Dr. Aziz Agents" (the hub), from .env on the PC or Render -> Environment. Nothing secret in the code.
run_all.py sets the agents' addresses (/legal, /phd), their inside ports and their one-login secrets itself."""
import os
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
if not os.getenv("NO_DOTENV"):  # tests set NO_DOTENV=1: they never read the real .env
    load_dotenv(HERE / ".env")  # values already set (Render, tests) win over the file


def _text(name, default=""):
    return (os.getenv(name) or default).strip()


def _number(name, default, kind=float):
    try:
        return kind(_text(name) or default)
    except ValueError:
        return kind(default)


def _yes(name, default):
    value = _text(name).lower()
    return default if not value else value in ("1", "true", "yes", "on")


ON_RENDER = bool(os.getenv("RENDER"))
OWNER_NAME = _text("OWNER_NAME", "Dr. Aziz")

# --- His one login (the same 6 months as the email assistant) ---
HUB_USERNAME = _text("HUB_USERNAME")
HUB_PASSWORD = os.getenv("HUB_PASSWORD") or ""            # not stripped: spaces can be part of a password
SECRET_KEY = _text("SECRET_KEY")                           # signs the login cookie (python app.py new-secret)
LOGIN_DAYS = _number("LOGIN_DAYS", 180, int)               # 180 days = about 6 months
LOGIN_MAX_WRONG = _number("LOGIN_MAX_WRONG", 10, int)      # wrong passwords from one address in 15 min -> 15 min wait

def _web_link(name, default):
    """An outside website's address from .env (only https:// - anything else falls back to the default)."""
    value = _text(name, default)
    return value if value.lower().startswith("https://") else default


# Planner 5D: the Architect card's button opens it in its own window (he plans and sees the 3D there)
PLANNER5D_URL = _web_link("PLANNER5D_URL", "https://planner5d.com/")
# ... in GOOGLE CHROME (default "chrome"), also when the hub is open in Safari: iPhone / iPad and Android open the
# Chrome app; Windows / Mac in another browser get a note to copy the link into Chrome. "any" = the browser he is in.
PLANNER5D_BROWSER = "any" if _text("PLANNER5D_BROWSER", "chrome").lower() == "any" else "chrome"

# --- The agents. Each one: its address (/legal - this hub forwards it to the agent's inside port) and the secret it
# shares with this hub (its SSO_SECRET). An agent without an address is shown as "coming soon". "links": outside
# websites shown on its card, each opened in a new window (never in this one).
AGENTS = [
    {"key": "legal", "name": "Legal Advisor", "name_ar": "المستشار القانوني",
     "about": "His legal archive: cases, courts, contracts and the emails about them, with a lawyer's eye.",
     "icon": "legal", "url": _text("LEGAL_URL").rstrip("/"), "secret": _text("LEGAL_SSO_SECRET"),
     "port": _number("LEGAL_PORT", 0, int)},
    {"key": "phd", "name": "PhD & Digital Identity", "name_ar": "الدكتوراه والهوية الرقمية",
     "about": "His PhD brain: papers, books, articles and posts; his themes, lectures and drafts in his voice.",
     "icon": "phd", "url": _text("PHD_URL").rstrip("/"), "secret": _text("PHD_SSO_SECRET"),
     "port": _number("PHD_PORT", 0, int)},
    {"key": "architect", "name": "Architect", "name_ar": "المعماري",
     "about": "Sketch to plan, 3D and interior: his architecture studio.",
     "icon": "architect", "url": _text("ARCHITECT_URL").rstrip("/"), "secret": _text("ARCHITECT_SSO_SECRET"),
     "port": _number("ARCHITECT_PORT", 0, int),
     "links": [{"label": "Planner 5D", "url": PLANNER5D_URL, "browser": PLANNER5D_BROWSER}]},
]
SSO_SECONDS = 60                                           # a link into an agent works this long, once

HOST = _text("HOST", "0.0.0.0" if ON_RENDER else "127.0.0.1")
PORT = _number("PORT", 8000, int)
DATA_DIR = Path(_text("DATA_DIR") or HERE / "data")       # Render: /var/data (the disk): data/legal, data/phd ...
OPEN_BROWSER = _yes("OPEN_BROWSER", not ON_RENDER)
LOGIN_ON = bool(HUB_USERNAME and HUB_PASSWORD)
