"""Offline, curated catalog corrections. No network access at runtime."""
import json,re,unicodedata
from pathlib import Path

RULES=json.loads(Path(__file__).with_name('bibliographic_rules.json').read_text(encoding='utf-8'))

def k(s):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFC',str(s or '')).strip()).casefold()

AUTHOR_ALIASES={a:g['canonical'] for g in RULES['authors'] for a in [g['canonical'],*g['variants']]}
AUTHOR_SOURCES={k(a):g['source'] for g in RULES['authors'] for a in [g['canonical'],*g['variants']]}
SERIES_ALIASES={k(a):g['canonical'] for g in RULES['series'] for a in [g['canonical'],*g['variants']]}
UNIVERSES={k(a):tuple(g['path']) for g in RULES['universes'] for a in g['labels']}
EDITORIAL={(k(x['author']),k(x['series'])) for x in RULES['editorial']}
WORKS={(k(x['author']),k(t)):(x['series'],str(x['number'])) for x in RULES['works'] for t in x['titles']}

def canonical_series(s):return SERIES_ALIASES.get(k(s),s)
def universe_path(s):return UNIVERSES.get(k(canonical_series(s)),())
def editorial(a,s):return (k(a),k(s)) in EDITORIAL
def known_work(a,t):return WORKS.get((k(a),k(t)))
