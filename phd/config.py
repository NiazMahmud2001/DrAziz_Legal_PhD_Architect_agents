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
APP_NAME = "PhD Advisor"

# --- Login: one user name and password, from .env. A device that logged in stays in for LOGIN_DAYS. ---
APP_USERNAME = _text("APP_USERNAME")
APP_PASSWORD = os.getenv("APP_PASSWORD") or ""          # not stripped: spaces can be part of a password
SECRET_KEY = _text("SECRET_KEY")                         # signs the login cookies (python app.py new-secret)
LOGIN_DAYS = _number("LOGIN_DAYS", 180, int)             # 180 days = about 6 months
LOGIN_MAX_WRONG = _number("LOGIN_MAX_WRONG", 10, int)    # wrong passwords from one address in 15 min -> blocked 15 min
# false = no login for Dr. Aziz's pages (on this PC, or when a combined app in front of it does the login).
# Keep true on a server anyone can reach: without it, anyone with the link reads his papers and spends the AI money.
# /admin always keeps its own login.
LOGIN_REQUIRED = _yes("LOGIN_REQUIRED", True)
# --- One login for all his agents: "Dr. Aziz Agents" (the hub) sends him in with a one-time link /sso?t=... ---
# HUB_URL: /hub when everything runs in one service (run_all.py sets it); empty = this app logs in by itself.
# SSO_SECRET: shared only with the hub (run_all.py makes it from SECRET_KEY).
HUB_URL = _text("HUB_URL").rstrip("/")
SSO_SECRET = _text("SSO_SECRET")

# The system manager page (/admin): disk space. Its own login, different from Dr. Aziz's.
ADMIN_USERNAME = _text("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD") or ""
ADMIN_HOURS = _number("ADMIN_HOURS", 12, int)            # the admin login lasts this long

# --- Web server ---
HOST = _text("HOST", "0.0.0.0" if ON_RENDER else "127.0.0.1")
PORT = _number("PORT", 8030, int)
OPEN_BROWSER = _yes("OPEN_BROWSER", not ON_RENDER)

# --- Where the data lives ---
DATA_DIR = Path(_text("DATA_DIR") or HERE / "data")     # Render: /var/data (the disk)
# One database per source, made on the PC by Other Code\phd_ingest.py. Each has its own range of file ids, so a
# reference [D<id>.<part>] always points at one file. (100,001-199,999 = papers uploaded in this app: papers.db.)
SOURCES = {
    "phd_files": {"label": "PhD files", "first": 1, "last": 99_999},
    "books": {"label": "Books", "first": 200_001, "last": 299_999},
    "newspaper": {"label": "Newspaper articles", "first": 300_001, "last": 399_999},
    "x_posts": {"label": "X posts", "first": 400_001, "last": 1_399_999},
    "instagram": {"label": "Instagram", "first": 1_400_001, "last": 2_399_999},
}
for _key, _s in SOURCES.items():
    _s["db"] = DATA_DIR / f"{_key}.db"
PHD_DB = SOURCES["phd_files"]["db"]
OLD_PHD_DB = DATA_DIR / "phd.db"                          # before Dec 2026: one file; taken over as phd_files.db
PAPERS_DB = DATA_DIR / "papers.db"                        # papers uploaded in this app (same shape, ids 100001+)
PAPER_FILES = DATA_DIR / "paper_files"                    # the uploaded files themselves
APP_DB = DATA_DIR / "app.db"                              # this app: chats, themes, lectures, meaning search, log, costs
INGEST_DIR = Path(_text("INGEST_DIR") or HERE.parent / "Other Code" / "data")   # python app.py copy-db takes them here
# The original files on this PC, to open them next to the text (collection name -> folder). Missing = not offered.
ORIGINALS = {"PhD files": Path(_text("PHD_FILES_DIR") or HERE.parent / "Dr Sister sent File"),
             "Books": Path(_text("BOOKS_DIR") or HERE.parent / "Book_scan_pdf")}
MAX_DB_UPLOAD_MB = _number("MAX_DB_UPLOAD_MB", 2000, int)  # biggest database (or .gz) uploaded in /admin
UPLOAD_MAX_MB = _number("UPLOAD_MAX_MB", 20, int)         # biggest file attached to a question (twice that for all)
GUIDE_MAX_CHARS = _number("GUIDE_MAX_CHARS", 80000, int)  # his own guide (Themes page): longest text; it goes with every question
# A long attached file: this many letters go with the question, the AI reads the rest in parts of this size
# (read_attachment, at most 60000 a part); the whole text is kept up to ATTACH_TEXT_MAX_CHARS.
ATTACH_INLINE_CHARS = _number("ATTACH_INLINE_CHARS", 60000, int)
ATTACH_TEXT_MAX_CHARS = _number("ATTACH_TEXT_MAX_CHARS", 3000000, int)

# --- AI: OpenAI GPT-6 Luna, straight from OpenAI ---
OPENAI_API_KEY = _text("OPENAI_API_KEY")
OPENAI_BASE_URL = _text("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
OPENAI_MODEL = _text("OPENAI_MODEL", "gpt-6-luna")
# How much the model thinks before it answers: none, minimal, low, medium, high. Research questions: low or medium.
OPENAI_REASONING_EFFORT = _text("OPENAI_REASONING_EFFORT", "medium")
MAX_OUTPUT_TOKENS = _number("MAX_OUTPUT_TOKENS", 0, int)  # longest answer (thinking included); 0 = no limit
MAX_TOOL_ROUNDS = _number("MAX_TOOL_ROUNDS", 12, int)          # most look-ups (search / read) for one question
RESEARCH_MAX_TOOL_ROUNDS = _number("RESEARCH_MAX_TOOL_ROUNDS", 30, int)  # the same in 🔬 Research mode
AI_TIMEOUT_SECONDS = _number("AI_TIMEOUT_SECONDS", 180, int)
# Web search for public, general knowledge (theories, cases, recent events, official reports). Never his own texts.
WEB_SEARCH = _yes("WEB_SEARCH", True)
WEB_SEARCH_COUNTRY = _text("WEB_SEARCH_COUNTRY", "AE")
# Reading uploaded papers: scanned pages / pictures are read (OCR) by this model; Arabic PhD papers get an English
# version too (books are read in their own language only, like phd_ingest.py).
OCR_MODEL = _text("OCR_MODEL") or OPENAI_MODEL
OCR_EFFORT = _text("OCR_EFFORT", "low")
OCR_THREADS = max(1, _number("OCR_THREADS", 4, int))
# Papers he uploads here: the most the AI may write in one call (0 = no limit). A limit stops the bill when an
# OCR model starts writing the same line again and again.
PAPER_OCR_MAX_TOKENS = _number("PAPER_OCR_MAX_TOKENS", 12000, int)              # one scanned page: text + English
PAPER_TRANSLATE_MAX_TOKENS = _number("PAPER_TRANSLATE_MAX_TOKENS", 12000, int)  # one piece of text into English
PAPER_CHECK_MAX_TOKENS = _number("PAPER_CHECK_MAX_TOKENS", 1500, int)          # "is it for his PhD?" check
TRANSLATE_UPLOADS = _yes("TRANSLATE_UPLOADS", True)       # PhD papers uploaded here: add the English (not books)

# Meaning search (vectors). Built once with: python app.py vectors (or Settings -> Build).
EMBED_MODEL = _text("EMBED_MODEL", "text-embedding-3-large")
EMBED_DIMS = _number("EMBED_DIMS", 1024, int)

# Prices in US$ per 1 million tokens (only used to show what each answer cost).
PRICE_IN = _number("PRICE_IN", 0.10)
PRICE_CACHED = _number("PRICE_CACHED", 0.01)
PRICE_OUT = _number("PRICE_OUT", 0.50)
PRICE_WEB_SEARCH = _number("PRICE_WEB_SEARCH", 0.01)     # per web search
PRICE_EMBED = _number("PRICE_EMBED", 0.13)

# Book cards (Themes -> 5. Book cards), made here by the AI from the books' text: for every book its name and
# reference, a summary of about BOOK_CARD_SHARE % of it, what in it matches him, key points with pages to cite,
# and the knowledge card of his guide. The cost is shown first; a run stops at BOOK_CARD_MAX_USD.
BOOK_CARD_SHARE = _number("BOOK_CARD_SHARE", 25, int)
BOOK_CARD_CHUNK_WORDS = _number("BOOK_CARD_CHUNK_WORDS", 6000, int)   # pages read together (one AI call)
BOOK_CARD_WORKERS = _number("BOOK_CARD_WORKERS", 3, int)              # AI calls at the same time
BOOK_CARD_LANGUAGE = _text("BOOK_CARD_LANGUAGE", "book")              # book = each book's own language, or e.g. English
BOOK_CARD_EFFORT = _text("BOOK_CARD_EFFORT", "low")
BOOK_CARD_MAX_USD = _number("BOOK_CARD_MAX_USD", 10.0)

AI_ON = bool(OPENAI_API_KEY)
ADMIN_ON = bool(ADMIN_USERNAME and ADMIN_PASSWORD)
