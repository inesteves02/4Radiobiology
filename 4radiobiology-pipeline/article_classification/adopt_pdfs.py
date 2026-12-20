#!/usr/bin/env python3
"""
adopt_pdfs.py — give hand-downloaded PDFs the PMID_<pmid>.pdf name the
pipeline keys everything on.

Most papers in the manual database are paywalled and will never be in PMC, so
their full text has to be fetched by hand. A PDF saved straight from the
publisher lands in `articles/` under a name like
`PIIS0360301608004045_16.pdf`, which carries no PMID — so the row's provenance,
its bibliography lookup and its join back to the DB all break.

This script identifies each such PDF and renames it. Identification order:

  1. a DOI printed in the first pages
  2. an Elsevier PII in the text  ('PII S0360-3016(08)00404-5')
  3. an Elsevier PII in the *filename* (how publisher downloads are named)
  4. the article title, matched against article_classification.csv

Then the DOI is resolved to a PMID through article_classification.csv, falling
back to a PubMed DOI search. Nothing is renamed unless a PMID is found, and an
existing PMID_<pmid>.xml wins — the XML is structured, so a PDF of the same
paper is redundant.

Usage:
    python article_classification/adopt_pdfs.py            # report only
    python article_classification/adopt_pdfs.py --apply    # actually rename
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARTICLES_DIR = ROOT / "articles"
CLASSIFICATION_CSV = ROOT / "article_classification" / "article_classification.csv"

# FILL IN before running: same values as in article_classification.py
# (see README -> Configuration). Never commit the filled-in values.
EMAIL = ""          # your email address: NCBI requires one
NCBI_API_KEY = ""   # optional: your NCBI API key

_DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"<>,;)\]]+")
# 'S0360-3016(08)00404-5', with or without the punctuation the filename drops.
_PII_TEXT_RE = re.compile(r"PII\s*(S[0-9X]{4}-?[0-9X]{4}\(\d{2}\)\d{5}-?[0-9X])", re.I)
_PII_NAME_RE = re.compile(r"(S\d{16,17}[0-9X]?)", re.I)


def norm_doi(s: str) -> str:
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", str(s).strip().lower())
    return s.rstrip(".").strip()


def pii_to_doi(pii: str) -> str:
    """Elsevier PII -> DOI. '10.1016/' + the PII, punctuation restored."""
    p = re.sub(r"[^0-9A-Za-z]", "", pii).upper()
    if len(p) < 17 or not p.startswith("S"):
        return ""
    # S 0360 3016 (08) 00404 5  ->  S0360-3016(08)00404-5
    body = f"{p[0:5]}-{p[5:9]}({p[9:11]}){p[11:16]}-{p[16]}"
    return f"10.1016/{body}"


def pdf_head_text(path: Path, pages: int = 3) -> str:
    try:
        import fitz
    except ImportError:
        raise SystemExit("Needs PyMuPDF — pip install pymupdf")
    try:
        with fitz.open(path) as doc:
            n = min(pages, len(doc))
            return "\n".join(doc[i].get_text("text") for i in range(n))
    except Exception as e:
        print(f"  ⚠ cannot read {path.name}: {type(e).__name__}: {e}",
              file=sys.stderr)
        return ""


def load_classification() -> list[dict]:
    if not CLASSIFICATION_CSV.is_file():
        return []
    with CLASSIFICATION_CSV.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def identify(path: Path, rows: list[dict]) -> tuple[str, str]:
    """Return (doi, how) for one PDF. ('', '') when it cannot be identified."""
    text = pdf_head_text(path)

    for m in _DOI_RE.finditer(text):
        d = norm_doi(m.group(0))
        # Skip DOIs that belong to the journal's own boilerplate, not the paper.
        if d and not d.endswith(("/", ".")):
            return d, "DOI in text"

    m = _PII_TEXT_RE.search(text)
    if m:
        d = pii_to_doi(m.group(1))
        if d:
            return norm_doi(d), "PII in text"

    m = _PII_NAME_RE.search(path.stem)
    if m:
        d = pii_to_doi(m.group(1))
        if d:
            return norm_doi(d), "PII in filename"

    # Title match: first substantial line of the PDF against the CSV titles.
    lines = [l.strip() for l in text.splitlines() if len(l.strip()) > 25]
    if lines and rows:
        head = " ".join(lines[:3]).lower()
        best, best_score = None, 0.0
        for r in rows:
            t = (r.get("title") or "").strip().lower()
            if not t:
                continue
            score = SequenceMatcher(None, head[:160], t[:160]).ratio()
            if score > best_score:
                best, best_score = r, score
        if best and best_score >= 0.72:
            return norm_doi(best.get("doi", "")), f"title match ({best_score:.0%})"

    return "", ""


def doi_to_pmid(doi: str, rows: list[dict]) -> str:
    for r in rows:
        if norm_doi(r.get("doi", "")) == doi and (r.get("pmid") or "").strip():
            return r["pmid"].strip()
    try:
        from Bio import Entrez
    except ImportError:
        return ""
    Entrez.email = EMAIL
    if NCBI_API_KEY:
        Entrez.api_key = NCBI_API_KEY
    try:
        with Entrez.esearch(db="pubmed", term=f"{doi}[AID]", retmax=1) as h:
            res = Entrez.read(h)
        ids = res.get("IdList") or []
        time.sleep(0.2)
        return ids[0] if ids else ""
    except Exception as e:
        print(f"  ⚠ PubMed lookup failed for {doi}: {type(e).__name__}",
              file=sys.stderr)
        return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true",
                    help="Perform the renames (default: report only)")
    ap.add_argument("--dir", default=str(ARTICLES_DIR),
                    help="Folder to scan (default: articles/)")
    args = ap.parse_args()

    folder = Path(args.dir)
    if not folder.is_dir():
        raise SystemExit(f"Not a folder: {folder}")

    loose = [p for p in sorted(folder.glob("*.pdf"))
             if not re.search(r"PMID[_-]?\d+", p.name, re.I)]
    if not loose:
        print("No unidentified PDFs — every *.pdf already carries a PMID.")
        return

    rows = load_classification()
    print(f"{len(loose)} PDF(s) without a PMID in the name\n")

    renamed = skipped = failed = 0
    for p in loose:
        doi, how = identify(p, rows)
        if not doi:
            print(f"  ✗ {p.name}\n      could not identify — rename it by hand "
                  f"to PMID_<pmid>.pdf")
            failed += 1
            continue

        pmid = doi_to_pmid(doi, rows)
        if not pmid:
            print(f"  ✗ {p.name}\n      {doi}  ({how}) — no PubMed record; "
                  f"rename by hand if you know the PMID")
            failed += 1
            continue

        target = p.with_name(f"PMID_{pmid}.pdf")
        xml = p.with_name(f"PMID_{pmid}.xml")
        if xml.is_file():
            # Leaving it in articles/ would make the pipeline extract the same
            # paper twice — once from the XML, once from the PDF — and emit two
            # sets of rows for it. Move it out of the way instead.
            dest = folder / "superseded_by_xml" / p.name
            print(f"  → {p.name}\n      {doi} -> PMID {pmid}, but {xml.name} "
                  f"already exists — moving to {dest.parent.name}/ so it is not "
                  f"extracted twice")
            if args.apply:
                dest.parent.mkdir(exist_ok=True)
                p.rename(dest)
            skipped += 1
            continue
        if target.exists():
            print(f"  ⊘ {p.name}\n      {target.name} already exists — skipping")
            skipped += 1
            continue

        print(f"  ✓ {p.name}\n      {doi}  ({how})  ->  {target.name}")
        if args.apply:
            p.rename(target)
        renamed += 1

    print(f"\n  {renamed} to rename, {skipped} skipped, {failed} unidentified")
    if renamed and not args.apply:
        print("  (dry run — re-run with --apply to perform the renames)")


if __name__ == "__main__":
    main()
