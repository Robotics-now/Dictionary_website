# OPEN Dictionary

<div align="center">

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)

**A fast, multilingual dictionary experience powered by the OPEN Dictionary API.**

</div>

## Table of Contents

- [Overview](#overview)
- [How It Works](#how-it-works)
- [Features](#features)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Project Structure](#project-structure)
- [API Routes](#api-routes)
- [Using the Interface](#using-the-interface)
- [Caching and External Services](#caching-and-external-services)
- [Adding and Rebuilding Word Lists](#adding-and-rebuilding-word-lists)
- [Adding a Language](#adding-a-language)
- [Development and Troubleshooting](#development-and-troubleshooting)
- [Deployment](#deployment)
- [License](#license)

## Overview

OPEN Dictionary is a FastAPI web application with a responsive, single-page interface. The server proxies dictionary requests to the OPEN Dictionary API so that `OPEN_API_KEY` remains private, while the browser receives cached, formatted definition and pronunciation data.

The website is available at [dictionary.roboticsnow.dpdns.org](https://dictionary.roboticsnow.dpdns.org).

The included interface supports English and acronym lookups, search suggestions, spelling corrections, synonyms and antonyms, part-of-speech sections, word-of-the-day results, pronunciation audio, and light/dark themes.

The frontend is contained in `templates/index.html`, with the styles and browser-side JavaScript included alongside the page markup. No separate frontend build step or JavaScript framework is required.

## How It Works

The application uses a small proxy architecture:

```text
Browser
  │
  ├── GET /                    Render the dictionary page
  ├── GET /api/languages       Discover available languages
  ├── GET /api/suggest         Read local autocomplete indexes
  └── GET /api/define          Look up a word
                    │
                    ▼
FastAPI server (app.py)
  ├── Keeps OPEN_API_KEY off the browser
  ├── Loads word indexes at startup
  ├── Validates input and language codes
  └── Caches repeated responses
                    │
                    ▼
OPEN Dictionary API and pronunciation services
```

Search suggestions are not fetched from the dictionary API. They come from sorted local word indexes generated from `data/words.txt` or a language-specific word file. The server combines these results with recent searches stored in the browser.

## Features

- Debounced search suggestions from a local word index
- Keyboard-navigable suggestions and `/` shortcut for search
- Definitions grouped by part of speech
- Clickable synonyms and antonyms
- "Showing results for" notices for corrected searches
- Word of the day
- IPA, syllable, accent, and licensed audio information
- Text-to-speech pronunciation fallback
- English and acronym language modes
- In-memory TTL caching for definitions, suggestions, and pronunciation data
- Server-side API key handling
- Responsive desktop and mobile layout
- Persistent light/dark theme selection
- Shareable word and language URLs
- Recent searches retained separately for each language
- Loading and error states for failed or unavailable lookups
- Accessible language-menu and suggestion-list keyboard navigation
- Browser text-to-speech fallback when an audio service is unavailable

## Quick Start

### 1. Create a virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure the API key

Create a `.env` file in the project root:

```dotenv
OPEN_API_KEY=your_open_api_key
OPEN_API_BASE=https://api.roboticsnow.dpdns.org
```

`OPEN_API_BASE` is optional and defaults to the value shown above.

### 4. Start the server

```bash
uvicorn app:app --reload
```

Open <http://127.0.0.1:8000>.

For a network-accessible local server:

```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```

The development server reloads `app.py` when Python files change. Word-list changes are loaded during application startup, so restart the server after rebuilding or replacing a file in `data/`.

### Requirements

- Python 3.10 or newer
- An OPEN Dictionary API key
- Network access to the configured dictionary API
- Optional network access to the public pronunciation services used for audio and IPA data

The Python dependencies are:

| Package | Purpose |
| --- | --- |
| `fastapi` | HTTP routes and application lifespan |
| `uvicorn` | ASGI development and production server |
| `httpx` | Outbound API and audio requests |
| `jinja2` | HTML template rendering |
| `python-dotenv` | Loading configuration from `.env` |

## Configuration

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `OPEN_API_KEY` | Yes | None | Key used by the server to authenticate with the OPEN Dictionary API |
| `OPEN_API_BASE` | No | `https://api.roboticsnow.dpdns.org` | Base URL for the OPEN Dictionary API |

Without `OPEN_API_KEY`, the application starts, but definition requests return a server-configuration error.

Keep `.env` private and do not commit API keys or credentials. The repository does not use environment variables in the browser; only the FastAPI backend sends the key to the configured API.

You can override the API base when running locally:

```bash
OPEN_API_KEY=your_open_api_key OPEN_API_BASE=https://your-api.example uvicorn app:app --reload
```

Values in the shell take precedence when you combine them with a `.env` file.

## Project Structure

```text
dictionary_website/
├── app.py               # FastAPI application, routes, proxying, and caches
├── build_wordlist.py    # Utility for generating English and acronym word lists
├── requirements.txt     # Python dependencies
├── RUN.md               # Brief run notes
├── data/
│   └── words.txt        # English suggestions: word<TAB>commonness
└── templates/
    └── index.html       # Application HTML, CSS, and browser JavaScript
```

The virtual environment and `.env` file are local runtime files and should not be deployed as project source.

## API Routes

| Route | Purpose |
| --- | --- |
| `GET /` | Render the dictionary interface |
| `GET /api/languages` | List configured languages |
| `GET /api/suggest?q=<prefix>&lang=<code>` | Return search suggestions |
| `GET /api/define?word=<word>&lang=<code>` | Return definitions and metadata |
| `GET /api/wotd` | Return the word of the day |
| `GET /api/pronounce?word=<word>&lang=<code>` | Return pronunciation audio |
| `GET /api/pronunciation?word=<word>&lang=<code>` | Return IPA and accent variants |

Interactive API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) while the server is running.

### Request Notes

- `lang` is a language code from `LANGUAGES`, such as `eng` or `acr`.
- `word` and `q` are URL-encoded by the browser.
- Definition queries accept up to 64 characters and are normalized to one space between words.
- Unsupported language codes return HTTP 400.
- Missing API-key or upstream configuration errors are reported by the server instead of being exposed in the browser.
- API timeout, connection, rate-limit, authentication, and malformed-response failures use distinct HTTP status codes where available.

## Using the Interface

- Enter a word or acronym, then press Enter or select a suggestion.
- Press `/` anywhere outside the search field to focus it and select the current text.
- Use the arrow keys to move through suggestion results and language options.
- Select a synonym or antonym to open it as a new lookup.
- Switch language from the language button in the search row.
- Search the word of the day with **Full entry**.
- Select the volume icon to hear audio pronunciation. If audio playback fails, the browser may use text-to-speech.
- Use the theme button in the header to switch between the persistent light and dark themes.

The browser stores the selected theme and up to eight recent searches per language in `localStorage`. Clearing browser site data removes this history and resets the theme.

## Caching and External Services

The server keeps a small in-memory TTL cache. Cached entries are lost when the process restarts and are not shared between multiple server workers.

| Cached item | TTL |
| --- | --- |
| Definitions with results | 1 hour |
| Empty dictionary results | 5 minutes |
| Word of the day | 30 minutes |
| Pronunciation variants | 6 hours |
| Pronunciation audio | Browser cache: 24 hours |

Lookups use the OPEN Dictionary API configured by `OPEN_API_KEY`. Pronunciation audio is currently proxied from Google Translate TTS, while IPA, accent, syllable, licensing, and source metadata are obtained from the Dictionary API service. Availability and behavior of these external services can change independently of this project.

## Adding and Rebuilding Word Lists

Search suggestions use `data/words.txt`, with one `word<TAB>commonness` entry per line. A public English list is included.

Rebuild it from the public `dwyl/english-words` list:

```bash
pip install wordfreq
python build_wordlist.py
```

Build from a SQLite database with a specific table and headword column:

```bash
python build_wordlist.py --db dictionary.db --table eng --column word
```

To build an acronym suggestion list:

```bash
python build_wordlist.py --acronyms --db dictionary.db --table acr --column <acronym-column>
```

This writes `data/acronyms.txt`. Restart the server after changing word-list files so the indexes are rebuilt.

If no language-specific file exists, the frontend still uses that language's recent searches for autofill. This makes the acronym mode usable immediately, although it cannot provide a complete acronym prefix index until `data/acronyms.txt` is added.

## Adding a Language

Languages are configured in the `LANGUAGES` dictionary near the top of `app.py`. Each entry defines the language label, placeholder, sample searches, thesaurus and part-of-speech display, and optional suggestion file.

```python
"spa": {
    "label": "Spanish",
    "placeholder": "Buscar una palabra...",
    "samples": ["hola", "casa", "sereno"],
    "thesaurus": False,
    "pos": True,
    "file": "words_spa.txt",
    "pronunciation_lang": "es",
}
```

The language key must match the language code expected by the OPEN Dictionary API. `pronunciation_lang` is the language code expected by the external pronunciation-data service; add it for every language that should provide IPA data. Optional files belong in `data/` and use the following formats:

- English-style lists: `word<TAB>commonness`
- Plain language or acronym lists: one entry per line

Without a word-list file, the language uses its currently available suggestions.

## Development and Troubleshooting

### Run with a non-reloading process

```bash
uvicorn app:app --host 127.0.0.1 --port 8000
```

Use reload mode while developing and a production process manager for longer-running deployments.

### Missing API key

If definitions return `Server is missing OPEN_API_KEY`, verify that:

1. `.env` exists in the project root.
2. The file contains `OPEN_API_KEY=...`.
3. The server was restarted after creating or changing `.env`.

### No search suggestions

Confirm that `data/words.txt` exists and contains `word<TAB>commonness` lines. Then restart Uvicorn. For a language-specific list, verify the `file` value in `LANGUAGES` and the filename in `data/`.

### API or pronunciation failures

Check network access from the server, especially when running in a container or restricted environment. Also verify that `OPEN_API_BASE` points to the correct host and that the API key is valid. Pronunciation audio and IPA metadata come from separate services and may be unavailable even if definition lookups succeed.

### Port already in use

Choose another port:

```bash
uvicorn app:app --host 127.0.0.1 --port 8080
```

## Deployment

For a basic self-hosted deployment, run Uvicorn behind a reverse proxy such as Nginx or Caddy:

```bash
uvicorn app:app --host 127.0.0.1 --port 8000
```

Before exposing the application publicly:

- Set `OPEN_API_KEY` through the hosting provider's secret manager or deployment environment.
- Set `OPEN_API_BASE` when the public API is hosted on a custom domain.
- Serve the site over HTTPS.
- Add a reverse proxy, firewall, or rate limit appropriate for your deployment.
- Configure enough memory and restart behavior for the cache and `httpx` client.
- Consider a separate process for a multi-worker deployment and a shared cache if cross-worker cache reuse is important.
- Do not serve `.env`, `.venv`, database exports, or source control directories publicly.

## License

No license file is currently included in this repository. Add a license before distributing or publishing the project.
