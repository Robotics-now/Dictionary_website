# OPEN Dictionary

A dictionary site built on the [OPEN API](https://api.roboticsnow.dpdns.org), styled to match it. FastAPI backend, vanilla JS frontend.

- Search autofill (debounced, keyboard navigable, `/` to focus)
- Word of the day (from the API's `word_of_the_day` field)
- Definitions grouped by part of speech, clickable synonyms/antonyms, "showing results for" on spell correction
- API key stays on the server; lookups are cached

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put your key in OPEN_API_KEY
uvicorn app:app --reload
```

Open http://127.0.0.1:8000. In production: `uvicorn app:app --host 0.0.0.0 --port 8000`.

## Autofill word list

The OPEN API has no suggestions endpoint, so autofill uses `data/words.txt` (word, tab, commonness), loaded at startup. A list is included. To match your API exactly, rebuild it from your database:

```bash
pip install wordfreq
python scripts/build_wordlist.py --db dictionary.db --table eng --column word
```

## Acronyms

Pick English or Acronyms from the language dropdown in the search bar. Acronym lookups work out of the box; autofill for acronyms uses your recent searches. For full suggestions, export the headwords from your database (the column name depends on your schema):

```bash
python scripts/build_wordlist.py --acronyms --db dictionary.db --table acr --column <acronym column>
```

## Adding a language

Languages are defined in one place: the `LANGUAGES` dict near the top of `app.py`. Add an entry (the key is the language code your OPEN API expects in its URL), restart, and it appears in the dropdown automatically:

```python
"spa": {"label": "Spanish", "placeholder": "Buscar una palabra…", "samples": ["hola", "casa"],
        "thesaurus": False, "pos": True, "file": "words_spa.txt"},
```

`thesaurus` and `pos` control whether the thesaurus card and part-of-speech labels are shown. `file` is an optional autofill list in `data/` (one entry per line); without it, autofill uses recent searches only.
