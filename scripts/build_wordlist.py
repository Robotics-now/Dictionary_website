"""Build data/words.txt (word<TAB>commonness) used for search autofill.

  pip install wordfreq
  python scripts/build_wordlist.py                       # public English word list
  python scripts/build_wordlist.py --db dictionary.db --table eng --column word
  python scripts/build_wordlist.py --acronyms --db dictionary.db --table acr --column <acronym column>
                                                         # exact headwords from your API's database
"""
import argparse, re, sqlite3, urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/dwyl/english-words/master/words_alpha.txt"
ap = argparse.ArgumentParser()
ap.add_argument("--acronyms", action="store_true", help="export data/acronyms.txt (needs --db, --table, --column)")
ap.add_argument("--db"); ap.add_argument("--table", default="eng"); ap.add_argument("--column", default="word")
a = ap.parse_args()

if a.db:
    con = sqlite3.connect(a.db)
    raw = [r[0] for r in con.execute(f'SELECT DISTINCT "{a.column}" FROM "{a.table}"') if r[0]]
else:
    raw = urllib.request.urlopen(URL, timeout=60).read().decode().split()

if a.acronyms:
    acr = sorted({str(w).strip() for w in raw if str(w).strip()})
    out = Path(__file__).resolve().parent.parent / "data" / "acronyms.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(acr), encoding="utf-8")
    print(f"Wrote {len(acr):,} acronyms to {out}")
    raise SystemExit

from wordfreq import zipf_frequency
ok = re.compile(r"^[a-z][a-z' -]*$")
words = {w.strip().lower() for w in raw}
words = sorted(w for w in words if ok.match(w) and (len(w) > 1 or w in "ai"))
out = Path(__file__).resolve().parent.parent / "data" / "words.txt"
out.parent.mkdir(exist_ok=True)
out.write_text("\n".join(f"{w}\t{zipf_frequency(w, 'en'):.2f}" for w in words), encoding="utf-8")
print(f"Wrote {len(words):,} words to {out}")
