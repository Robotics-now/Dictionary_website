"""OPEN Dictionary - FastAPI backend.

Proxies the OPEN API so the API key stays on the server, caches lookups,
serves search autofill suggestions, and exposes the word of the day.
"""
import bisect
import heapq
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.templating import Jinja2Templates

load_dotenv()
BASE = Path(__file__).parent
API_BASE = os.getenv("OPEN_API_BASE", "https://api.roboticsnow.dpdns.org").rstrip("/")
API_KEY = os.getenv("OPEN_API_KEY", "")
WORD_RE = re.compile(r"^[\w .'&/-]{1,64}$")


class Fail(Exception):
    def __init__(self, status, msg):
        self.status, self.msg = status, msg


class TTLCache:
    def __init__(self, size=2000):
        self.data, self.size = {}, size

    def get(self, key):
        hit = self.data.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        self.data.pop(key, None)

    def set(self, key, value, ttl):
        if len(self.data) >= self.size:
            self.data.pop(next(iter(self.data)))
        self.data[key] = (time.time() + ttl, value)


cache = TTLCache()
client = httpx.AsyncClient(timeout=15)
class Index:
    """Sorted prefix index used for search autofill."""

    def __init__(self):
        self.keys: list[str] = []
        self.meta: dict[str, tuple[str, float]] = {}

    def load(self, path: Path):
        if not path.exists():
            return
        for line in path.read_text(encoding="utf-8").splitlines():
            w, _, sc = line.partition("\t")
            w = w.strip()
            if w:
                self.meta.setdefault(w.lower(), (w, float(sc or 0)))
        self.keys = sorted(self.meta)

    def suggest(self, prefix: str, limit: int = 8) -> list[str]:
        p = prefix.lower()
        lo = bisect.bisect_left(self.keys, p)
        hi = bisect.bisect_left(self.keys, p + "\uffff")
        # exact match first, then most common, then shortest
        best = heapq.nsmallest(limit, self.keys[lo:hi], key=lambda k: (k != p, -self.meta[k][1], len(k), k))
        return [self.meta[k][0] for k in best]


# To add a language, add an entry here (the code is what the OPEN API expects in its URL)
# and, optionally, a word list in data/<file> (one entry per line) for autofill.
LANGUAGES = {
    "eng": {
        "label": "English", "placeholder": "Search a word…",
        "samples": ["serendipity", "ephemeral", "eloquent", "ambiguous", "perseverance"],
        "thesaurus": True, "pos": True, "file": "words.txt",
    },
    "acr": {
        "label": "Acronyms", "placeholder": "Search an acronym, e.g. NASA…",
        "samples": ["NASA", "ASAP", "FAQ", "DIY", "CEO"],
        "thesaurus": False, "pos": False, "file": "acronyms.txt",
    },
}
indexes = {code: Index() for code in LANGUAGES}


def load_indexes():
    for code, cfg in LANGUAGES.items():
        indexes[code].load(BASE / "data" / cfg["file"])


def split(s):
    return [x.strip() for x in s.split(",") if x.strip()] if s else []


async def fetch_entry(lang: str, word: str) -> dict:
    if not API_KEY:
        raise Fail(503, "Server is missing OPEN_API_KEY. Add it to .env and restart.")
    key = (lang, word.lower())
    if (hit := cache.get(key)) is not None:
        return hit
    url = f"{API_BASE}/api/{quote(API_KEY, safe='')}/{lang}/{quote(word, safe='')}"
    try:
        r = await client.get(url)
    except httpx.TimeoutException:
        raise Fail(504, "The dictionary API took too long to respond.")
    except httpx.RequestError:
        raise Fail(502, "Could not reach the dictionary API.")
    if r.status_code in (401, 403):
        raise Fail(502, "The dictionary API rejected the API key.")
    if r.status_code == 429:
        raise Fail(429, "Rate limit reached. Try again in a moment.")
    try:
        d = r.json()
        assert r.status_code == 200
    except (ValueError, AssertionError):
        raise Fail(502, f"Unexpected response from the dictionary API ({r.status_code}).")
    out = {
        "word": d.get("word") or word,
        "lang": lang,
        "error": d.get("error"),
        "word_of_the_day": d.get("word_of_the_day"),
        "results": [
            {
                "definition": x.get("definition") or "",
                "pos": x.get("pos_name") or x.get("pos") or "",
                "synonyms": split(x.get("synonyms")),
                "antonyms": split(x.get("antonyms")),
            }
            for x in d.get("results") or []
        ],
    }
    cache.set(key, out, 3600 if out["results"] else 300)
    return out


@asynccontextmanager
async def lifespan(_):
    load_indexes()
    yield
    await client.aclose()


app = FastAPI(title="OPEN Dictionary", lifespan=lifespan)
templates = Jinja2Templates(directory=BASE / "templates")


@app.exception_handler(Fail)
async def fail_handler(_, exc: Fail):
    return JSONResponse({"error": exc.msg}, status_code=exc.status)


@app.get("/")
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/languages")
async def api_languages():
    return [{"code": c, **{k: v for k, v in cfg.items() if k != "file"}} for c, cfg in LANGUAGES.items()]


@app.get("/api/suggest")
async def api_suggest(q: str = "", lang: str = "eng"):
    q = q.strip()[:64]
    if lang not in LANGUAGES or not q:
        return {"suggestions": []}
    return {"suggestions": indexes[lang].suggest(q)}


@app.get("/api/define")
async def api_define(word: str = "", lang: str = "eng"):
    if lang not in LANGUAGES:
        raise Fail(400, f"Language '{lang}' is not supported.")
    word = " ".join(word.split())
    if not WORD_RE.match(word):
        raise Fail(400, "Please enter a valid word (up to 64 characters).")
    return await fetch_entry(lang, word)


@app.get("/api/wotd")
async def api_wotd():
    if (hit := cache.get("wotd")) is not None:
        return hit
    probe = await fetch_entry("eng", "hello")  # every response carries word_of_the_day
    w = probe.get("word_of_the_day")
    if not w:
        raise Fail(502, "No word of the day available.")
    entry = await fetch_entry("eng", w)
    out = {"word": w, "results": entry["results"][:2]}
    cache.set("wotd", out, 1800)
    return out
