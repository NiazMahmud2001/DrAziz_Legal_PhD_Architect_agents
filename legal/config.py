"""Settings, read from .env on the PC or from Render -> Environment on the server.

Nothing secret is written in the code. See .env.example for every setting.
"""
import os
import time
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")  # values already set (Render, tests) win over the file

# His clock is UAE time, also on servers that run on UTC (Render).
if hasattr(time, "tzset"):
    os.environ["TZ"] = (os.getenv("APP_TIMEZONE") or "Asia/Dubai").strip()
    time.tzset()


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


ON_RENDER = bool(os.getenv("RENDER"))  # Render sets RENDER=true on its servers
OWNER_NAME = _text("OWNER_NAME", "Dr. Aziz")

# --- Login: one user name and password, from .env. A device that logged in stays in for LOGIN_DAYS. ---
APP_USERNAME = _text("APP_USERNAME")
APP_PASSWORD = os.getenv("APP_PASSWORD") or ""          # not stripped: spaces can be part of a password
SECRET_KEY = _text("SECRET_KEY")                         # signs the login cookie (python app.py new-secret)
LOGIN_DAYS = _number("LOGIN_DAYS", 180, int)             # 180 days = about 6 months
# --- One login for all his agents: "Dr. Aziz Agents" (the hub) sends him in with a one-time link /sso?t=... ---
# HUB_URL: /hub when everything runs in one service (run_all.py sets it); empty = this app logs in by itself.
# SSO_SECRET: shared only with the hub (run_all.py makes it from SECRET_KEY).
HUB_URL = _text("HUB_URL").rstrip("/")
SSO_SECRET = _text("SSO_SECRET")
LOGIN_MAX_WRONG = _number("LOGIN_MAX_WRONG", 10, int)    # wrong passwords from one address in 15 min -> blocked 15 min

# --- Web server ---
HOST = _text("HOST", "0.0.0.0" if ON_RENDER else "127.0.0.1")
PORT = _number("PORT", 8020, int)
OPEN_BROWSER = _yes("OPEN_BROWSER", not ON_RENDER)

# --- Where the data lives ---
DATA_DIR = Path(_text("DATA_DIR") or HERE / "data")     # Render: /var/data (the disk)
LEGAL_DB = DATA_DIR / "legal.db"                          # the papers: text + English per page (from legal_ingest.py)
APP_DB = DATA_DIR / "app.db"                              # this app: chats, emails, meaning search, activity log
BUNDLED_DB = HERE / "data" / "legal.db"                   # a copy shipped with the code (used if DATA_DIR has none)
INGEST_DB = Path(_text("INGEST_DB") or HERE.parent / "other Code" / "data" / "legal.db")
# The original PDF / Word files, to open them next to the text. Only read. Empty or missing = not offered.
LEGAL_FILES_DIR = Path(_text("LEGAL_FILES_DIR") or HERE.parent / "C Lawyer identity - legal files")
MAX_UPLOAD_MB = _number("MAX_UPLOAD_MB", 300, int)        # biggest legal.db that may be uploaded in Settings
UPLOAD_MAX_MB = _number("UPLOAD_MAX_MB", 20, int)         # biggest file attached to a question (twice that for all)

# --- AI: OpenAI GPT-6 Luna, straight from OpenAI ---
OPENAI_API_KEY = _text("OPENAI_API_KEY")
OPENAI_BASE_URL = _text("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
OPENAI_MODEL = _text("OPENAI_MODEL", "gpt-6-luna")
# How much the model thinks before it answers: none, minimal, low, medium, high. Legal questions: low or medium.
OPENAI_REASONING_EFFORT = _text("OPENAI_REASONING_EFFORT", "low")
MAX_OUTPUT_TOKENS = _number("MAX_OUTPUT_TOKENS", 0, int)  # longest answer (thinking included); 0 = no limit
MAX_TOOL_ROUNDS = _number("MAX_TOOL_ROUNDS", 12, int)          # most look-ups (search / read) for one question
AI_TIMEOUT_SECONDS = _number("AI_TIMEOUT_SECONDS", 180, int)
# Web search for laws (UAE, Dubai, Iraq, Cyprus, Spain). Only general legal words are searched, never his names.
WEB_SEARCH = _yes("WEB_SEARCH", True)
WEB_SEARCH_COUNTRY = _text("WEB_SEARCH_COUNTRY", "AE")
# Web search for laws only looks at these official sites (and their sub-sites). "any" = the whole web.
LAW_SITES_DEFAULT = (
    # UAE: federal laws, Ministry of Justice, government portal, Dubai and Ajman, Dubai Land, DIFC, Abu Dhabi courts
    "uaelegislation.gov.ae,moj.gov.ae,u.ae,dc.gov.ae,dlp.dubai.gov.ae,dubailand.gov.ae,ajman.gov.ae,difccourts.ae,"
    "adjd.gov.ae,"
    # Iraq: legislation database of the judicial council, Ministry of Justice, parliament
    "iraqld.hjc.iq,hjc.iq,moj.gov.iq,parliament.iq,"
    # Cyprus, Spain, and EU law (it applies in both)
    "cylaw.org,supremecourt.gov.cy,boe.es,poderjudicial.es,congreso.es,eur-lex.europa.eu,curia.europa.eu")
_LAW_SITES = _text("LAW_SITES", LAW_SITES_DEFAULT)
LAW_SITES = [] if _LAW_SITES.lower() == "any" else [s.strip() for s in _LAW_SITES.split(",") if s.strip()]

# Meaning search (vectors). Built once with: python app.py vectors (or Settings -> Build).
EMBED_MODEL = _text("EMBED_MODEL", "text-embedding-3-large")
EMBED_DIMS = _number("EMBED_DIMS", 1024, int)

# Prices in US$ per 1 million tokens (only used to show what each answer cost).
PRICE_IN = _number("PRICE_IN", 0.10)
PRICE_CACHED = _number("PRICE_CACHED", 0.01)
PRICE_OUT = _number("PRICE_OUT", 0.50)
PRICE_WEB_SEARCH = _number("PRICE_WEB_SEARCH", 0.01)     # per web search
PRICE_EMBED = _number("PRICE_EMBED", 0.13)

# --- His legal emails: the legal email archive in the email assistant (Dr Codel), through its Legal API ---
EMAIL_API_URL = _text("EMAIL_API_URL").rstrip("/")       # http://dr-email-assistant:10000 on Render
EMAIL_API_KEY = _text("EMAIL_API_KEY")                   # ea_legal_... (from: python email_data.py new-legal-key)
# Scanned pages of an email's attachments read (OCR) at once when the AI opens the email; more on request.
EMAIL_OCR_PAGES = _number("EMAIL_OCR_PAGES", 8, int)
EMAIL_API_TIMEOUT = _number("EMAIL_API_TIMEOUT", 300, int)  # seconds: reading scanned pages can take a while

# --- The system manager page (/admin): upload a newer legal.db, see the disk. Its own login - NOT Dr. Aziz's. ---
ADMIN_USERNAME = _text("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD") or ""
ADMIN_HOURS = _number("ADMIN_HOURS", 12, int)             # the admin login lasts this long
MAX_DB_UPLOAD_MB = _number("MAX_DB_UPLOAD_MB", 2000, int) # biggest legal.db (or .gz) uploaded in /admin

AI_ON = bool(OPENAI_API_KEY)
ADMIN_ON = bool(ADMIN_USERNAME and ADMIN_PASSWORD)
EMAIL_ON = bool(EMAIL_API_URL and EMAIL_API_KEY)
