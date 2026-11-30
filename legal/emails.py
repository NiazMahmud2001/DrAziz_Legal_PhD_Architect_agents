"""His legal emails, from the email assistant (Dr Codel) through its read-only Legal API.

The email assistant keeps the LEGAL EMAIL ARCHIVE: every legal / court email of all his mailboxes since 2014 (built on
the PC from the mail backup by build_archive.py), plus the new ones it files under ⚖️ Lawyers / 🏛️ Court orders. Each
email has a number (E<n>) that stays the same.

Attachments: the text inside PDF / Word / Excel files was read by code. Scanned pages and pictures are read (OCR) by
the email assistant the first time they are needed, and the text is kept there: each page is paid for once.
Nothing is copied here except a small note of each email's subject and date (to show citations), and nothing is ever
sent, moved or deleted in his mailboxes: the API can only read.
"""
import threading
import time

import httpx

import config
import store

API = "/api/v1/legal/archive"
_STATUS = {"at": 0.0, "value": None, "lock": threading.Lock()}
_FILES = {"client": None}  # one connection for attachment downloads


class EmailError(RuntimeError):
    pass


def _get(path, params=None, stream=False, timeout=None, method="GET", content=None):
    """One call to the Legal API (GET; POST / DELETE only for the papers), waiting and trying again when it says
    'too many requests'."""
    if not config.EMAIL_ON:
        raise EmailError("The email link is off: set EMAIL_API_URL and EMAIL_API_KEY in .env.")
    headers = {"Authorization": "Bearer " + config.EMAIL_API_KEY}
    timeout = timeout or config.EMAIL_API_TIMEOUT
    for attempt in range(4):
        try:
            if stream:
                if _FILES["client"] is None:
                    _FILES["client"] = httpx.Client(timeout=httpx.Timeout(180, connect=20))
                client = _FILES["client"]
                response = client.send(client.build_request("GET", config.EMAIL_API_URL + path, headers=headers),
                                       stream=True)
            else:
                body = content() if callable(content) else content  # a big file: a fresh stream for each try
                response = httpx.request(method, config.EMAIL_API_URL + path, headers=headers, params=params,
                                         content=body, timeout=httpx.Timeout(timeout, connect=20))
        except httpx.TransportError as err:
            if attempt < 2:
                time.sleep(5)
                continue
            raise EmailError(f"The email assistant could not be reached at {config.EMAIL_API_URL} "
                             f"({type(err).__name__}). Is it running? Is EMAIL_API_URL right?") from err
        if response.status_code == 200:
            return response
        if stream:
            response.read()
            response.close()
        if response.status_code == 429 and attempt < 3:
            time.sleep(min(60, int(response.headers.get("Retry-After") or 30)))
            continue
        try:
            detail = str(response.json().get("detail") or "")
        except ValueError:
            detail = response.text[:200]
        if response.status_code == 401:
            raise EmailError("The email assistant did not accept EMAIL_API_KEY. Make a new key there "
                             "(python email_data.py new-legal-key) and set both sides again.")
        if response.status_code == 405 and method != "GET":
            raise EmailError("The email assistant does not let this app add papers (LEGAL_API_WRITE=false there, "
                             "or it runs an older version).")
        if response.status_code in (400, 413):
            raise EmailError(detail or "The email assistant refused the file.")
        if response.status_code == 403:
            raise EmailError("The email assistant only lets the private network in (LEGAL_API_PRIVATE_ONLY=true). "
                             "That works on Render only; on the PC set LEGAL_API_PRIVATE_ONLY=false there.")
        if response.status_code == 404:
            if detail.lower().startswith("not found") and path.rstrip("/") == API:
                raise EmailError("The email assistant's Legal API is off (or too old): set LEGAL_API_KEY_SHA256 there "
                                 "and deploy its newest version.")
            raise EmailError(detail or "Not found in the email assistant.")
        raise EmailError(f"The email assistant answered {response.status_code}: {detail[:300]}")
    raise EmailError("The email assistant keeps saying 'too many requests'. Try again later.")


# --- citations: a small note of every email seen, so [E12] can be shown without asking again ------------------
def _remember(emails):
    rows = [(e["ref"], e.get("subject") or "", e.get("date") or "", e.get("from") or "") for e in emails if "ref" in e]
    if rows:
        with store.db() as con:
            con.executemany("INSERT INTO email_refs(n, subject, date, sender) VALUES(?, ?, ?, ?) ON CONFLICT(n) DO "
                            "UPDATE SET subject=excluded.subject, date=excluded.date, sender=excluded.sender", rows)


def _short(e):
    """An email as the AI and the page get it in a list (ref = 'E<n>')."""
    out = {"ref": f"E{e['ref']}", "email_id": e["ref"], "date": e.get("date") or "", "from": e.get("from") or "",
           "to": e.get("to") or "", "subject": e.get("subject") or "", "mailbox": e.get("mailbox") or "",
           "groups": e.get("groups") or [], "summary": e.get("summary") or "",
           "attachments": [a.get("name") for a in e.get("attachments") or []]}
    waiting = sum(int(a.get("waiting_ocr") or 0) for a in e.get("attachments") or [])
    if waiting:
        out["scanned_pages_not_read_yet"] = waiting
    if e.get("found"):
        out["found"] = e["found"]
    if e.get("matched_attachments"):
        out["found_in_attachments"] = e["matched_attachments"]
    return out


# --- what the app and the AI use -------------------------------------------------------------------------------
def status(refresh=False):
    """How many legal emails there are (asked at most once a minute). configured = the link is set;
    available = the email assistant answered and has an archive."""
    if not config.EMAIL_ON:
        return {"configured": False, "available": False, "total": 0, "error": ""}
    with _STATUS["lock"]:
        if not refresh and _STATUS["value"] is not None and time.time() - _STATUS["at"] < 60:
            return _STATUS["value"]
    try:
        s = _get(API, {"sync": 1} if refresh else None, timeout=120).json()
        value = {"configured": True, "available": bool(s.get("available")), "total": int(s.get("emails") or 0),
                 "first": s.get("first") or "", "last": s.get("last") or "", "accounts": s.get("accounts") or {},
                 "waiting_pages": int(s.get("waiting_pages") or 0), "read_by_ai": int(s.get("read_by_ai") or 0),
                 "added_here": int(s.get("added_here") or 0), "last_sync": s.get("last_sync") or "",
                 "error": s.get("sync_error") or ("" if s.get("available") else
                                                  "The email assistant has no legal email archive yet (upload it in its /admin).")}
    except EmailError as err:
        value = {"configured": True, "available": False, "total": 0, "error": str(err)}
    with _STATUS["lock"]:
        _STATUS.update(at=time.time(), value=value)
    return value


def refresh():
    """Asks the email assistant to put its newest ⚖️ / 🏛️ emails into the archive now."""
    return status(refresh=True)


def search(query="", since=None, until=None, limit=10, group=None):
    """Legal emails about `query` (best first; also finds other spellings of names), or the newest ones."""
    params = {"q": (query or "")[:500], "limit": max(1, min(int(limit or 10), 50))}
    for k, v in (("since", since), ("until", until), ("group", group)):
        if v:
            params[k] = str(v)[:10]
    found = _get(f"{API}/emails", params).json().get("emails") or []
    _remember(found)
    return [_short(e) for e in found]


def page(query="", group=None, offset=0, limit=50):
    """For the Emails page: newest first, or the best matches."""
    params = {"q": (query or "")[:500], "limit": limit, "offset": max(0, int(offset or 0))}
    if group in ("lawyer", "court"):
        params["group"] = group
    data = _get(f"{API}/emails", params).json()
    _remember(data.get("emails") or [])
    return {"emails": [_short(e) for e in data.get("emails") or []], "total": data.get("total"),
            "next_offset": data.get("next_offset")}


def read(email_id, ocr_pages=None, max_chars=40000):
    """One email in full, with the text of its attachments. Up to ocr_pages scanned pages that were never read are
    read now by the email assistant (OCR) and kept there."""
    ocr = config.EMAIL_OCR_PAGES if ocr_pages is None else int(ocr_pages)
    try:
        e = _get(f"{API}/emails/{int(email_id)}", {"ocr": max(0, ocr), "max_chars": max_chars},
                 timeout=config.EMAIL_API_TIMEOUT).json()
    except EmailError as err:
        if "not found" in str(err).lower():
            return None
        raise
    _remember([e])
    out = _short(e)
    out.update(cc=e.get("cc") or "", folder=e.get("folder") or "", body=e.get("body") or "")
    atts = []
    for a in e.get("attachments") or []:
        item = {"attachment_no": a.get("no"), "name": a.get("name"), "type": a.get("type"), "size": a.get("size"),
                "status": a.get("status"), "pages": a.get("pages") or 0}
        if a.get("waiting_ocr"):
            item["scanned_pages_not_read_yet"] = a["waiting_ocr"]
        if a.get("status") == "skipped":
            item["note"] = a.get("note") or "not read"
        if a.get("text"):
            item["text"] = a["text"]
        atts.append(item)
    out["attachments"] = atts
    if e.get("problems"):
        out["problems"] = e["problems"]
    return out


def read_attachment(email_id, attachment_no, parts=None, max_chars=60000):
    """One attachment page by page (parts like '1-5,8'; None = all). Scanned pages among them are read now."""
    params = {"ocr": 1, "max_chars": max_chars}
    if parts:
        params["parts"] = str(parts)[:200]
    try:
        return _get(f"{API}/emails/{int(email_id)}/attachments/{int(attachment_no)}", params,
                    timeout=config.EMAIL_API_TIMEOUT).json()
    except EmailError as err:
        if "not found" in str(err).lower():
            return None
        raise


def attachment(email_id, attachment_no):
    """The attachment file, streamed from the email assistant. Returns (file name, open response) or None."""
    try:
        e = _get(f"{API}/emails/{int(email_id)}", {"ocr": 0, "max_chars": 2000}).json()
    except EmailError as err:
        if "not found" in str(err).lower():
            return None
        raise
    for a in e.get("attachments") or []:
        if a.get("no") == attachment_no and a.get("status") != "skipped":
            return a.get("name") or "attachment", _get(f"{API}/emails/{int(email_id)}/attachments/"
                                                       f"{int(attachment_no)}/file", stream=True)
    return None


def ref_label(email_id):
    with store.db() as con:
        r = con.execute("SELECT subject, date, sender FROM email_refs WHERE n=?", (int(email_id),)).fetchone()
    if not r:
        return None
    return {"name": r["subject"] or "(no subject)", "label": (r["date"] or "")[:10], "file": r["sender"] or ""}


def for_vectors():
    """The emails stay in the email assistant: the meaning search covers the papers only (emails are found there
    with keyword search, which also knows other spellings of names)."""
    return iter(())
