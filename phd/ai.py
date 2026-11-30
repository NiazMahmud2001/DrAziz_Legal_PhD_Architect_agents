"""OpenAI, called directly (no OpenRouter): the Responses API for answers and the Embeddings API
for meaning search. Plain HTTPS with httpx, so nothing depends on one SDK version.

Every request has store=false: OpenAI does not keep the answer for later use. (OpenAI may still keep
API traffic up to 30 days to check for abuse, and does not train on API data.)
"""
import json
import time

import httpx

import config

_CLIENT = {"http": None}
_TEMPORARY = (408, 409, 429, 500, 502, 503, 504)


class AIError(RuntimeError):
    """fatal: no use trying again now (bad key, no credit). param: the setting OpenAI did not accept."""

    def __init__(self, message, fatal=False, param="", status=0):
        super().__init__(message)
        self.fatal, self.param, self.status = fatal, param or "", status


def _http():
    if _CLIENT["http"] is None:
        _CLIENT["http"] = httpx.Client(timeout=httpx.Timeout(config.AI_TIMEOUT_SECONDS, connect=20))
    return _CLIENT["http"]


def _headers():
    if not config.OPENAI_API_KEY:
        raise AIError("AI is off: put OPENAI_API_KEY in .env (or Render -> Environment).", fatal=True)
    return {"Authorization": "Bearer " + config.OPENAI_API_KEY, "Content-Type": "application/json"}


def _error(status, raw):
    """A plain-English reason from an OpenAI error answer."""
    try:
        err = json.loads(raw).get("error") or {}
    except (ValueError, AttributeError):
        err = {}
    message, code, param = str(err.get("message") or raw)[:400], str(err.get("code") or ""), str(err.get("param") or "")
    low = (message + " " + code).lower()
    if status == 401:
        return AIError("OpenAI did not accept the API key. Check OPENAI_API_KEY in .env (or Render -> Environment).",
                       fatal=True, status=status)
    if "insufficient_quota" in low or "billing" in low or "exceeded your current quota" in low:
        return AIError("The OpenAI account has no credit left. Add credit at platform.openai.com -> Billing.",
                       fatal=True, status=status)
    if status == 404 or "model_not_found" in low or "does not exist" in low:
        return AIError(f"The model '{config.OPENAI_MODEL}' is not available on this OpenAI account "
                       f"(check OPENAI_MODEL). OpenAI said: {message}", fatal=True, param=param, status=status)
    if status == 429:
        return AIError("OpenAI is busy (rate limit). Please try again in a minute.", status=status)
    if status >= 500:
        return AIError("OpenAI had a problem on its side. Please try again in a minute.", status=status)
    return AIError(f"OpenAI refused the request: {message}", param=param, status=status)


def _post_with_retry(path, body, stream):
    """Opens the request; waits and tries again (3 times) when OpenAI is busy. Returns an open response."""
    waits = [0, 3, 10]
    last = None
    for wait in waits:
        if wait:
            time.sleep(wait)
        try:
            request = _http().build_request("POST", config.OPENAI_BASE_URL + path, headers=_headers(), json=body)
            response = _http().send(request, stream=stream)
        except httpx.TransportError as err:
            last = AIError(f"Could not reach OpenAI ({type(err).__name__}). Check the internet connection.")
            continue
        if response.status_code == 200:
            return response
        raw = response.read().decode("utf-8", "replace")
        response.close()
        last = _error(response.status_code, raw)
        if response.status_code not in _TEMPORARY or last.fatal:
            raise last
    raise last


def stream_response(body):
    """One Responses API call with stream=true. Yields each event as a dict (it has a 'type')."""
    body = dict(body, stream=True, store=False)
    response = _post_with_retry("/responses", body, stream=True)
    try:
        data_lines = []
        for line in response.iter_lines():
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            elif not line.strip():
                if data_lines:
                    data = "\n".join(data_lines)
                    data_lines = []
                    if data == "[DONE]":
                        return
                    try:
                        event = json.loads(data)
                    except ValueError:
                        continue
                    yield event
        if data_lines:
            try:
                yield json.loads("\n".join(data_lines))
            except ValueError:
                pass
    except httpx.TransportError as err:
        raise AIError(f"The connection to OpenAI broke off ({type(err).__name__}). Please ask again.") from err
    finally:
        response.close()


def respond(body):
    """One Responses API call without streaming (reading a page, translating, a short check).
    Returns (text, usage, finish): finish is "" or why it stopped early (e.g. max_output_tokens)."""
    body = dict(body, stream=False, store=False)
    try:
        response = _post_with_retry("/responses", body, stream=False)
    except AIError as err:
        if err.status == 400 and "reasoning" in body and "reasoning" in (err.param + str(err)).lower():
            body = {k: v for k, v in body.items() if k != "reasoning"}  # this model does not take the setting
            response = _post_with_retry("/responses", body, stream=False)
        else:
            raise
    try:
        data = response.json()
    finally:
        response.close()
    text = "".join(c.get("text") or "" for item in data.get("output") or [] if item.get("type") == "message"
                   for c in item.get("content") or [] if c.get("type") == "output_text")
    finish = (data.get("incomplete_details") or {}).get("reason") or "" if data.get("status") == "incomplete" else ""
    return text, data.get("usage") or {}, finish


def embed(texts):
    """Vectors for a list of texts (meaning search). Returns (vectors, tokens used)."""
    body = {"model": config.EMBED_MODEL, "input": texts, "dimensions": config.EMBED_DIMS, "encoding_format": "float"}
    response = _post_with_retry("/embeddings", body, stream=False)
    try:
        data = response.json()
    finally:
        response.close()
    rows = sorted(data.get("data") or [], key=lambda d: d.get("index", 0))
    if len(rows) != len(texts):
        raise AIError("OpenAI sent back the wrong number of vectors.")
    return [r["embedding"] for r in rows], int((data.get("usage") or {}).get("total_tokens") or 0)


def answer_cost(usage, web_searches=0):
    """US$ for one answer, from the token counts OpenAI sends back."""
    tokens_in = int(usage.get("input_tokens") or 0)
    cached = int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0)
    tokens_out = int(usage.get("output_tokens") or 0)
    return ((tokens_in - cached) * config.PRICE_IN + cached * config.PRICE_CACHED
            + tokens_out * config.PRICE_OUT) / 1e6 + web_searches * config.PRICE_WEB_SEARCH
