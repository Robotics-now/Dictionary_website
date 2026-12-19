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
from fastapi.responses import JSONResponse, Response
from fastapi.templating import Jinja2Templates

load_dotenv()
BASE = Path(__file__).parent
API_BASE = os.getenv("OPEN_API_BASE", "https://api.roboticsnow.dpdns.org").rstrip("/")
API_KEY = os.getenv("OPEN_API_KEY", "")
WORD_RE = re.compile(r"^[\w .'&/-]{1,64}$")


class Fail(Exception):
    def __init__(self, status, msg):
        """Initialize an API failure with an HTTP status and public message."""
        self.status, self.msg = status, msg


class TTLCache:
    def __init__(self, size=2000):
        """Initialize an in-memory cache with a maximum entry count."""
        self.data, self.size = {}, size

    def get(self, key):
        """Return a cached value when it exists and has not expired."""
        hit = self.data.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        self.data.pop(key, None)

    def set(self, key, value, ttl):
        """Store a value in the cache for the requested number of seconds."""
        if len(self.data) >= self.size:
            self.data.pop(next(iter(self.data)))
        self.data[key] = (time.time() + ttl, value)


cache = TTLCache()
client = httpx.AsyncClient(timeout=15)
class Index:
    """Sorted prefix index used for search autofill."""

    def __init__(self):
        """Initialize empty sorted-key and word metadata collections."""
        self.keys: list[str] = []
        self.meta: dict[str, tuple[str, float]] = {}

    def load(self, path: Path):
        """Load and score words from a tab-separated word-list file."""
        if not path.exists():
            return
        for line in path.read_text(encoding="utf-8").splitlines():
            w, _, sc = line.partition("\t")
            w = w.strip()
            if w:
                try:
                    score = float(sc or 0)
                except (TypeError, ValueError):
                    continue
                self.meta.setdefault(w.lower(), (w, score))
        self.keys = sorted(self.meta)

    def suggest(self, prefix: str, limit: int = 8) -> list[str]:
        """Return ranked autocomplete suggestions matching a prefix."""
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
        "thesaurus": True, "pos": True, "file": "words.txt", "pronunciation_lang": "en",
    },
    "acr": {
        "label": "Acronyms", "placeholder": "Search an acronym, e.g. NASA…",
        "samples": ["NASA", "ASAP", "FAQ", "DIY", "CEO"],
        "thesaurus": False, "pos": False, "file": "acronyms.txt", "pronunciation_lang": "en",
    },
}
indexes = {code: Index() for code in LANGUAGES}


def load_indexes():
    """Load configured language word lists into the in-memory indexes."""
    for code, cfg in LANGUAGES.items():
        indexes[code].load(BASE / "data" / cfg["file"])


def split(s):
    """Split a comma-separated value into a clean list of nonempty strings."""
    return [x.strip() for x in s.split(",") if x.strip()] if s else []


def parse_upstream_json(response: httpx.Response) -> dict:
    """Parse an upstream JSON response and validate that it is an object."""
    try:
        data = response.json()
    except ValueError:
        raise Fail(502, "The dictionary API returned an invalid response.")
    if not isinstance(data, dict):
        raise Fail(502, "The dictionary API returned an invalid response.")
    return data


async def fetch_entry(lang: str, word: str) -> dict:
    """Fetch and normalize a dictionary entry for a language and word."""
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
    if not isinstance(d, dict):
        raise Fail(502, "The dictionary API returned an invalid response.")
    raw_results = d.get("results") or []
    if not isinstance(raw_results, list) or any(not isinstance(x, dict) for x in raw_results):
        raise Fail(502, "The dictionary API returned an invalid response.")
    out = {
        "word": d.get("word") or word,
        "lang": lang,
        "error": d.get("error"),
        "word_of_the_day": d.get("word_of_the_day"),
        "phonetic": d.get("phonetic") or d.get("ipa") or d.get("pronunciation") or "",
        "results": [
            {
                "definition": x.get("definition") or "",
                "pos": x.get("pos_name") or x.get("pos") or "",
                "synonyms": split(x.get("synonyms")),
                "antonyms": split(x.get("antonyms")),
            }
            for x in raw_results
        ],
    }
    cache.set(key, out, 3600 if out["results"] else 300)
    return out


@asynccontextmanager
async def lifespan(_):
    """Load data at startup and close the HTTP client during shutdown."""
    load_indexes()
    yield
    await client.aclose()


app = FastAPI(title="OPEN Dictionary", lifespan=lifespan)
templates = Jinja2Templates(directory=BASE / "templates")


@app.exception_handler(Fail)
async def fail_handler(_, exc: Fail):
    """Convert application failures into JSON error responses."""
    return JSONResponse({"error": exc.msg}, status_code=exc.status)


@app.get("/")
async def index(request: Request):
    """Render the dictionary's main HTML page."""
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/languages")
async def api_languages():
    """List the languages available to the dictionary and their settings."""
    return [{"code": c, **{k: v for k, v in cfg.items() if k != "file"}} for c, cfg in LANGUAGES.items()]


@app.get("/api/suggest")
async def api_suggest(q: str = "", lang: str = "eng"):
    """Return autocomplete suggestions for a word prefix."""
    q = q.strip()[:64]
    if lang not in LANGUAGES or not q:
        return {"suggestions": []}
    return {"suggestions": indexes[lang].suggest(q)}


@app.get("/api/define")
async def api_define(word: str = "", lang: str = "eng"):
    """Validate a word and return its dictionary definition."""
    if lang not in LANGUAGES:
        raise Fail(400, f"Language '{lang}' is not supported.")
    word = " ".join(word.split())
    if not WORD_RE.match(word) or "_" in word or any(char.isdigit() for char in word):
        raise Fail(400, "Please enter a valid word (up to 64 characters).")
    return await fetch_entry(lang, word)


@app.get("/api/wotd")
async def api_wotd():
    """Return the current word of the day and a short dictionary entry."""
    if (hit := cache.get("wotd")) is not None:
        return hit
    probe = await fetch_entry("eng", "hello")  # every response carries word_of_the_day
    w = probe.get("word_of_the_day")
    if not w:
        raise Fail(502, "No word of the day available.")
    entry = await fetch_entry("eng", w)
    out = {"word": w, "phonetic": entry.get("phonetic", ""), "results": entry["results"][:2]}
    cache.set("wotd", out, 1800)
    return out


@app.get("/api/pronounce")
async def api_pronounce(word: str = "", lang: str = "eng"):
    """Proxy synthesized pronunciation audio for a word."""
    word = " ".join(word.split())
    if not WORD_RE.match(word) or "_" in word or any(char.isdigit() for char in word):
        raise Fail(400, "Please enter a valid word (up to 64 characters).")
    if lang not in LANGUAGES:
        raise Fail(400, f"Language '{lang}' is not supported.")

    tts_lang = "en-US" if lang in ("eng", "acr") else lang
    url = (
        "https://translate.google.com/translate_tts"
        f"?ie=UTF-8&client=gtx&tl={quote(tts_lang, safe='')}"
        f"&q={quote(word, safe='')}&ttsspeed=0.85"
    )
    try:
        r = await client.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://translate.google.com/",
            },
        )
    except httpx.TimeoutException:
        raise Fail(504, "The pronunciation service took too long to respond.")
    except httpx.RequestError:
        raise Fail(502, "Could not reach the pronunciation service.")
    if r.status_code != 200 or not r.content:
        raise Fail(502, "Pronunciation audio is unavailable.")

    content_type = r.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if not content_type.startswith("audio/") or not content_type[6:]:
        raise Fail(502, "Pronunciation audio is unavailable.")
    return Response(
        content=r.content,
        media_type=content_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/api/pronunciation")
async def api_pronunciation(word: str = "", lang: str = "eng"):
    """Return detailed IPA, syllable, accent, and audio variants for a word."""
    word = " ".join(word.split())
    if not WORD_RE.match(word) or "_" in word or any(char.isdigit() for char in word):
        raise Fail(400, "Please enter a valid word (up to 64 characters).")
    if lang not in LANGUAGES:
        raise Fail(400, f"Language '{lang}' is not supported.")

    pronunciation_lang = LANGUAGES[lang].get("pronunciation_lang")
    if not pronunciation_lang:
        raise Fail(400, f"Pronunciation data is not configured for language '{lang}'.")

    cache_key = ("pronunciation", pronunciation_lang, word.lower())
    if (hit := cache.get(cache_key)) is not None:
        return hit

    url = (
        "https://api.dictionaryapi.dev/api/v2/entries/"
        f"{quote(pronunciation_lang, safe='')}/{quote(word, safe='')}"
    )
    try:
        r = await client.get(url)
    except httpx.TimeoutException:
        raise Fail(504, "The pronunciation guide took too long to respond.")
    except httpx.RequestError:
        raise Fail(502, "Could not reach the pronunciation data source.")

    if r.status_code == 404:
        out = {"word": word, "variants": []}
        cache.set(cache_key, out, 3600)
        return out
    if r.status_code != 200:
        raise Fail(502, f"The pronunciation data source returned {r.status_code}.")
    try:
        entries = r.json()
        if not isinstance(entries, list):
            raise ValueError
    except ValueError:
        raise Fail(502, "The pronunciation data source returned an invalid response.")

    variants, seen, sources = [], set(), set()
    entry_license = {}
    accents = {"uk": "UK", "us": "US", "au": "AU"}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        sources.update(
            source for source in entry.get("sourceUrls") or []
            if isinstance(source, str) and source.startswith("https://")
        )
        if not entry_license:
            entry_license = entry.get("license") or {}
        for phonetic in entry.get("phonetics") or []:
            if not isinstance(phonetic, dict):
                continue
            ipa = (phonetic.get("text") or "").strip()
            audio_url = (phonetic.get("audio") or "").strip()
            if not audio_url.startswith("https://api.dictionaryapi.dev/media/pronunciations/"):
                audio_url = ""
            if not ipa and not audio_url:
                continue
            match = re.search(r"-(uk|us|au)(?:-[^/]*)?\.mp3(?:$|\?)", audio_url, re.I)
            accent = accents.get(match.group(1).lower(), "Other") if match else "Other"
            identity = (accent, ipa, audio_url)
            if identity in seen:
                continue
            seen.add(identity)
            syllables = [part for part in re.sub(r"^[\[/]|[\]/]$", "", ipa).split(".") if part]
            license_info = phonetic.get("license") or entry.get("license") or {}
            variants.append({
                "accent": accent,
                "ipa": ipa,
                "syllables": syllables if len(syllables) > 1 else [],
                "audio_url": audio_url,
                "source_url": (
                    phonetic.get("sourceUrl", "")
                    if str(phonetic.get("sourceUrl", "")).startswith("https://") else ""
                ),
                "license_name": license_info.get("name") or "",
                "license_url": (
                    license_info.get("url", "")
                    if str(license_info.get("url", "")).startswith("https://") else ""
                ),
            })

    out = {
        "word": word,
        "variants": variants,
        "sources": sorted(sources),
        "license_name": entry_license.get("name") or "",
        "license_url": (
            entry_license.get("url", "")
            if str(entry_license.get("url", "")).startswith("https://") else ""
        ),
    }
    cache.set(cache_key, out, 21600)
    return out
