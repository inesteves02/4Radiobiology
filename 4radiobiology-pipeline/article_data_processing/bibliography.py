"""
Authoritative bibliographic metadata for an article — not from the LLM.

The 2026-08-20 run showed why this module exists: the extractor returned
`First Author = "Mavroidis"` on 113 of 125 rows spanning 45 of 50 distinct
articles, and invented DOIs to a plausible pattern
(`10.1016/j.ijrobp.2021.05.123`), reusing one across three different PMIDs.
Those fields are the ones an LLM has least reason to get right — they live in
the masthead and the reference list, both of which are full of *other* papers'
names — and the ones we least need it for, since every article in `articles/`
is keyed by its PMID.

Resolution order, cheapest and most reliable first:

  1. the JATS XML's own <article-meta> — exact, offline, no rate limit
  2. article_classification.csv — already holds doi/year/journal/title per PMID
  3. PubMed esummary via Entrez — for PDFs, and to fill in the first author,
     which the classification CSV does not store

Results are cached in `articles/.bibliography_cache.json` so a re-run costs no
network calls.

Public entry points:
    resolve(article_path, pmid=None) -> dict
    apply_to_rows(rows, bib)         -> int   (number of fields overwritten)
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
ARTICLES_DIR = ROOT / "articles"
CACHE_PATH = ARTICLES_DIR / ".bibliography_cache.json"
CLASSIFICATION_CSV = ROOT / "article_classification" / "article_classification.csv"

# FILL IN before running: same values as in
# article_classification/article_classification.py (see README -> Configuration).
# Never commit the filled-in values.
EMAIL = ""          # your email address: NCBI requires one
NCBI_API_KEY = ""   # optional: your NCBI API key

# Results-CSV columns this module owns. Anything the LLM put here is replaced.
BIB_COLUMNS = {
    "first_author": "First Author",
    "title": "Title",
    "journal": "Journal reference",
    "year": "Year",
    "doi": "DOI",
    "url": "URL",
}

_cache: dict | None = None


def _load_cache() -> dict:
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            _cache = {}
    return _cache


def save_cache() -> None:
    if _cache is None:
        return
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(_cache, indent=1, ensure_ascii=False),
                              encoding="utf-8")
    except Exception as e:
        print(f"  ⚠ Could not write {CACHE_PATH.name}: {e}", file=sys.stderr)


def pmid_of(path) -> str:
    m = re.search(r"PMID[_-]?(\d+)", Path(path).name, re.I)
    return m.group(1) if m else ""


# ══════════════════════════════════════════════════════════════════════════
# 1. JATS front matter
# ══════════════════════════════════════════════════════════════════════════
def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _find_all(root, name):
    for el in root.iter():
        if _local(el.tag) == name:
            yield el


def _text(el) -> str:
    return re.sub(r"\s+", " ", "".join(el.itertext())).strip() if el is not None else ""


def from_jats(xml_text: str) -> dict:
    """Pull bibliography out of a JATS <article-meta>. Exact and offline."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return {}

    meta = next(_find_all(root, "article-meta"), None)
    if meta is None:
        return {}

    out: dict[str, str] = {}

    title = next(_find_all(meta, "article-title"), None)
    if title is not None:
        out["title"] = _text(title)

    # First author = first <contrib contrib-type="author"> in document order.
    for contrib in _find_all(meta, "contrib"):
        if contrib.get("contrib-type") not in (None, "author"):
            continue
        surname = next(_find_all(contrib, "surname"), None)
        if surname is not None and _text(surname):
            out["first_author"] = _text(surname)
            break

    journal = next(_find_all(root, "journal-title"), None)
    if journal is not None:
        out["journal"] = _text(journal)

    # Prefer an explicit print/collection year over an e-pub date.
    years: list[str] = []
    for pd in _find_all(meta, "pub-date"):
        y = next(_find_all(pd, "year"), None)
        if y is not None and _text(y).isdigit():
            years.append(_text(y))
            if pd.get("pub-type") in ("ppub", "collection"):
                out["year"] = _text(y)
    if "year" not in out and years:
        out["year"] = min(years)

    for aid in _find_all(meta, "article-id"):
        if aid.get("pub-id-type") == "doi" and _text(aid):
            out["doi"] = _text(aid)
            break

    return {k: v for k, v in out.items() if v}


# ══════════════════════════════════════════════════════════════════════════
# 2. classification CSV
# ══════════════════════════════════════════════════════════════════════════
_cls_index: dict[str, dict] | None = None


def _classification_index() -> dict[str, dict]:
    global _cls_index
    if _cls_index is not None:
        return _cls_index
    _cls_index = {}
    if not CLASSIFICATION_CSV.is_file():
        return _cls_index
    import csv
    try:
        with CLASSIFICATION_CSV.open(encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                pmid = (r.get("pmid") or "").strip()
                if pmid:
                    _cls_index[pmid] = {
                        "doi": (r.get("doi") or "").strip(),
                        "year": (r.get("year") or "").strip(),
                        "journal": (r.get("journal") or "").strip(),
                        "title": (r.get("title") or "").strip().rstrip("."),
                    }
    except Exception as e:
        print(f"  ⚠ Could not read {CLASSIFICATION_CSV.name}: {e}", file=sys.stderr)
    return _cls_index


# ══════════════════════════════════════════════════════════════════════════
# 3. PubMed esummary
# ══════════════════════════════════════════════════════════════════════════
def from_pubmed(pmid: str) -> dict:
    """Fetch bibliography for one PMID. Returns {} on any failure."""
    if not pmid:
        return {}
    try:
        from Bio import Entrez
    except ImportError:
        return {}

    Entrez.email = EMAIL
    if NCBI_API_KEY:
        Entrez.api_key = NCBI_API_KEY

    for attempt in range(3):
        try:
            with Entrez.esummary(db="pubmed", id=pmid, retmode="xml") as h:
                recs = Entrez.read(h)
            break
        except Exception as e:
            if attempt == 2:
                print(f"  ⚠ PubMed lookup failed for PMID {pmid}: "
                      f"{type(e).__name__}", file=sys.stderr)
                return {}
            time.sleep(1.5 * (attempt + 1))
    else:
        return {}

    if not recs:
        return {}
    rec = recs[0]
    out: dict[str, str] = {}

    authors = rec.get("AuthorList") or []
    if authors:
        # 'Mavroidis P' -> 'Mavroidis'
        out["first_author"] = str(authors[0]).split()[0].strip(",")
    if rec.get("Title"):
        out["title"] = str(rec["Title"]).strip().rstrip(".")
    if rec.get("FullJournalName"):
        out["journal"] = str(rec["FullJournalName"]).strip()
    elif rec.get("Source"):
        out["journal"] = str(rec["Source"]).strip()
    pubdate = str(rec.get("PubDate") or rec.get("EPubDate") or "")
    m = re.search(r"(19|20)\d{2}", pubdate)
    if m:
        out["year"] = m.group(0)
    for aid in (rec.get("ArticleIds") or {}).items():
        if aid[0] == "doi" and aid[1]:
            out["doi"] = str(aid[1]).strip()
            break

    return {k: v for k, v in out.items() if v}


# ══════════════════════════════════════════════════════════════════════════
# Public
# ══════════════════════════════════════════════════════════════════════════
def resolve(article_path, pmid: str | None = None, use_network: bool = True) -> dict:
    """Best available bibliography for one article.

    Merges the three sources in precedence order, so a field missing from the
    XML (commonly the DOI) is still filled from PubMed. Cached by PMID, or by
    filename when the article carries no PMID.
    """
    path = Path(article_path)
    pmid = pmid or pmid_of(path)
    key = pmid or f"file::{path.name}"

    cache = _load_cache()
    if key in cache:
        return dict(cache[key])

    bib: dict[str, str] = {}

    if path.suffix.lower() != ".pdf" and path.is_file():
        try:
            bib.update(from_jats(path.read_text(encoding="utf-8", errors="replace")))
        except Exception as e:
            print(f"  ⚠ Could not read front matter of {path.name}: "
                  f"{type(e).__name__}", file=sys.stderr)

    if pmid:
        for k, v in _classification_index().get(pmid, {}).items():
            bib.setdefault(k, v)

        if use_network and ("first_author" not in bib or "doi" not in bib):
            for k, v in from_pubmed(pmid).items():
                bib.setdefault(k, v)

    if bib.get("doi"):
        bib.setdefault("url", f"https://doi.org/{bib['doi']}")
    if pmid:
        bib.setdefault("url", f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/")

    bib = {k: v for k, v in bib.items() if v}
    cache[key] = dict(bib)
    return bib


def apply_to_rows(rows: list[dict], bib: dict) -> int:
    """Overwrite the bibliographic columns of every row. Returns fields changed.

    Overwrite, not fill: a wrong value from the model is worse than an empty
    one, and it is the wrong values this module exists to remove. A field the
    resolver could not determine is left untouched.
    """
    if not bib or not rows:
        return 0
    changed = 0
    for row in rows:
        for key, column in BIB_COLUMNS.items():
            value = bib.get(key)
            if not value or column not in row:
                continue
            if str(row.get(column) or "").strip() != str(value):
                changed += 1
            row[column] = value
    return changed


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Resolve one article's bibliography")
    ap.add_argument("article", type=Path)
    ap.add_argument("--offline", action="store_true", help="Skip PubMed")
    args = ap.parse_args()
    b = resolve(args.article, use_network=not args.offline)
    save_cache()
    for k in ("first_author", "title", "journal", "year", "doi", "url"):
        print(f"  {k:14} {b.get(k, '—')}")
