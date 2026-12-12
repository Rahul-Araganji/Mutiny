"""Thin, defensive Gemini wrapper: structured JSON, cache, replay, bounded retries, full call log.

- Key from GEMINI_API_KEY / GOOGLE_API_KEY (environment or the project .env file). Never logged.
- Model from GEMINI_MODEL (default gemini-4-hydrogen: free tier, structured output).
- Every response (valid or not) is cached by a hash of (model, prompt, schema, settings), so an
  evaluation can be replayed offline: MUTINY_REPLAY=1 serves only from cache and never calls the API.
- 429 / 5xx / network drops: exponential backoff with jitter under a total deadline. A daily quota error stops at
  once (retrying cannot help) and is reported as QuotaExhausted.
- Every attempt is appended to data/results/gemini_calls.jsonl (purpose, model, latency, usage,
  outcome) for the cost / token report.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import re
import threading
import time

from . import config

DEFAULT_MODEL = "gemini-4-hydrogen"
CALL_LOG = os.path.join(config.RESULTS_DIR, "gemini_calls.jsonl")
TOTAL_DEADLINE_S = 900
REQUEST_TIMEOUT_S = float(os.environ.get("MUTINY_REQUEST_TIMEOUT", "300"))  # one slow call never hangs a run
MAX_ATTEMPTS = 6


class GeminiUnavailable(RuntimeError):
    pass


class QuotaExhausted(GeminiUnavailable):
    pass


def _load_env():
    if os.path.exists(config.ENV_FILE):
        with open(config.ENV_FILE, encoding="utf-8-sig") as fh:
            for line in fh:
                m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$", line)
                if m and m.group(1) not in os.environ:
                    os.environ[m.group(1)] = m.group(2).strip().strip('"').strip("'")


def api_key() -> str | None:
    _load_env()
    return os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")


def model_name() -> str:
    _load_env()
    return os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)


def replay_only() -> bool:
    return os.environ.get("MUTINY_REPLAY", "") == "1"


def _hash(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True).encode())
    return h.hexdigest()[:20]


def _log(entry: dict):
    entry["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(CALL_LOG, "a") as fh:
        fh.write(json.dumps(entry, default=str) + "\n")


def _usage_dict(resp) -> dict:
    for attr in ("usage", "usage_metadata"):
        u = getattr(resp, attr, None)
        if u is None:
            continue
        if hasattr(u, "model_dump"):
            return {k: v for k, v in u.model_dump().items() if v is not None}
        if isinstance(u, dict):
            return u
    return {}


def _text_of(resp) -> str:
    for attr in ("output_text", "text"):
        t = getattr(resp, attr, None)
        if isinstance(t, str) and t:
            return t
    raise GeminiUnavailable("response contained no text")


def _call_api(model: str, prompt: str, schema: dict, temperature: float):
    from google import genai  # imported lazily so the rest of Mutiny runs without the SDK

    # attempts=1: the SDK's own retries obey the server's Retry-After with no upper limit, so a used-up
    # daily quota made it sleep for 17 hours. generate_json does all retrying, under a deadline.
    opts = {"timeout": int(REQUEST_TIMEOUT_S * 1000), "retry_options": {"attempts": 1}}
    if os.environ.get("MUTINY_GEMINI_BASE_URL"):  # tests point this at a local fake server
        opts["base_url"] = os.environ["MUTINY_GEMINI_BASE_URL"]
    client = genai.Client(api_key=api_key(), http_options=opts)
    if hasattr(client, "interactions"):
        try:
            return client.interactions.create(
                model=model, input=prompt, timeout=REQUEST_TIMEOUT_S,
                response_format={"type": "text", "mime_type": "application/json", "schema": schema},
            )  # temperature: model default on this surface (recorded as requested, not enforced)
        except TypeError:
            pass  # older SDK surface; fall through
    return client.models.generate_content(
        model=model, contents=prompt,
        config={"response_mime_type": "application/json", "response_json_schema": schema,
                "temperature": temperature},
    )


def _bounded(fn, *args):
    """Run fn with a hard wall-clock limit, whatever the SDK does inside."""
    box = {}
    def work():
        try:
            box["value"] = fn(*args)
        except BaseException as e:  # noqa: BLE001 - re-raised in the caller's thread
            box["error"] = e
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(REQUEST_TIMEOUT_S + 15)
    if t.is_alive():
        raise TimeoutError(f"no answer within {REQUEST_TIMEOUT_S + 15:.0f} s (timed out)")
    if "error" in box:
        raise box["error"]
    return box["value"]


def _classify_error(e: Exception) -> tuple[str, float | None]:
    """-> (kind, suggested_delay). kind: rate | quota_day | server | network | client | other"""
    code = getattr(e, "code", None) or getattr(e, "status_code", None)
    msg = str(e)
    delay = None
    m = re.search(r"retry(?:Delay| in)[\"': ]+([\d.]+)s", msg, re.I)
    if m:
        delay = float(m.group(1))
    if code == 429 or "RESOURCE_EXHAUSTED" in msg:
        if re.search(r"per ?day|PerDay|daily", msg, re.I):
            return "quota_day", delay
        return "rate", delay
    if isinstance(code, int) and code >= 500:
        return "server", delay
    if "timeout" in type(e).__name__.lower() or "timed out" in msg.lower():
        return "server", delay  # retried under the total deadline
    if (isinstance(e, ConnectionError) or "connect" in type(e).__name__.lower()
            or re.search(r"name resolution|connection error|network is unreachable|getaddrinfo", msg, re.I)):
        return "network", delay  # nothing reached Gemini, so a retry costs no quota
    if isinstance(code, int) and 400 <= code < 500:
        return "client", delay
    return "other", delay


def generate_json(prompt: str, schema: dict, purpose: str, temperature: float = 0.4,
                  variant: int = 0) -> dict:
    """Returns {"data": parsed-or-None, "text", "cached", "model", "usage", "latency_s",
    "attempts", "request_id", "parse_error"}. Raises GeminiUnavailable when no answer can be had.
    `variant` lets a caller ask the same prompt again without hitting the cache (independent runs)."""
    model = model_name()
    rid = _hash(model, prompt, schema, temperature, variant)
    path = os.path.join(config.GEMINI_CACHE_DIR, rid + ".json")
    if os.path.exists(path):
        with open(path) as fh:
            rec = json.load(fh)
        rec["cached"] = True
        _log({"purpose": purpose, "request_id": rid, "model": model, "outcome": "cache_hit"})
        return rec
    if replay_only():
        raise GeminiUnavailable(f"replay mode: no cached answer for request {rid} ({purpose})")
    if not api_key():
        raise GeminiUnavailable("no Gemini API key: put GEMINI_API_KEY=... in the project .env file")

    start, attempt, last = time.time(), 0, None
    while attempt < MAX_ATTEMPTS and time.time() - start < TOTAL_DEADLINE_S:
        attempt += 1
        t0 = time.time()
        try:
            resp = _bounded(_call_api, model, prompt, schema, temperature)
            text = _text_of(resp)
            latency = time.time() - t0
            data, perr = None, None
            try:
                data = json.loads(text)
            except json.JSONDecodeError as je:
                perr = f"invalid JSON: {je}"
            rec = {"request_id": rid, "purpose": purpose, "model": model,
                   "model_version": getattr(resp, "model_version", None) or getattr(resp, "model", None),
                   "temperature": temperature, "text": text, "data": data, "parse_error": perr,
                   "usage": _usage_dict(resp), "latency_s": round(latency, 2), "attempts": attempt,
                   "cached": False}
            tmp = path + ".tmp"
            with open(tmp, "w") as fh:
                json.dump(rec, fh, indent=1, default=str)
            os.replace(tmp, path)
            _log({"purpose": purpose, "request_id": rid, "model": model, "outcome": "ok",
                  "latency_s": rec["latency_s"], "usage": rec["usage"], "attempt": attempt,
                  "parse_error": perr})
            return rec
        except GeminiUnavailable:
            raise
        except Exception as e:  # noqa: BLE001
            kind, delay = _classify_error(e)
            last = e
            _log({"purpose": purpose, "request_id": rid, "model": model, "outcome": f"error:{kind}",
                  "attempt": attempt, "error": str(e)[:300]})
            if kind == "quota_day":
                raise QuotaExhausted(f"daily Gemini quota exhausted: {str(e)[:200]}") from e
            if kind in ("client", "other"):
                raise GeminiUnavailable(f"Gemini request failed ({kind}): {str(e)[:300]}") from e
            wait = delay if delay else min(60, 2 ** attempt) * (0.5 + random.random())
            if time.time() - start + wait > TOTAL_DEADLINE_S:
                break
            time.sleep(wait)
    raise GeminiUnavailable(f"Gemini unavailable after {attempt} attempts: {str(last)[:300]}")
