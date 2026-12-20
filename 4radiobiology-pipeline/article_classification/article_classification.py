"""
TCP/NTCP/dose-response article fetcher — CSV-only, high-confidence filter.

Each run scores new articles on title + abstract for evidence that they fit a
radiobiological dose-response model and report parameters (D50, TD50, γ50,
LKB m/n, etc). Only articles with score >= MIN_CONFIDENCE_SCORE are written
to the output CSV. Low-confidence ones are tracked in seen_pmids.txt so we
don't re-fetch them on the next incremental run.

Full text for the accepted articles is fetched as XML: PMC, then Europe PMC,
then the Elsevier API for 10.1016 DOIs when ELSEVIER_API_KEY is set. Articles
no route can serve are marked fulltext_source=none, and every run retries them
— embargoed manuscripts reach PMC eventually, and a key added later applies to
everything already in the CSV.

State files (in STATE_DIR):
  high_confidence.csv  — output: every high-confidence article (one row each)
  seen_pmids.txt       — every PMID ever processed (one per line)
  last_run.txt         — ISO timestamp of last successful run

Usage:
    python article_classification.py                 # incremental run + retry
    python article_classification.py --backfill-only # only the retry
    python article_classification.py --no-backfill   # only the incremental run
"""

import argparse
import csv
import os
import re
import time
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import requests
from Bio import Entrez

# ============================================================
# CONFIG
# ============================================================
# FILL IN before running (see README -> Configuration). Never commit the
# filled-in values: this repository is public.
EMAIL = ""          # your email address: NCBI requires one for PubMed queries
NCBI_API_KEY = ""   # optional: your NCBI API key; raises rate limit 3 -> 10/sec

# Output paths (mirrors the previous layout)
OUTPUT_DIR    = Path(__file__).resolve().parent.parent / "articles"
STATE_DIR     = Path(__file__).resolve().parent.parent / "article_classification"
HIGH_CONF_CSV = STATE_DIR / "article_classification.csv"
SEEN_PMIDS    = STATE_DIR / "seen_pmids.txt"
LAST_RUN      = STATE_DIR / "last_run.txt"
PDF_DIR       = OUTPUT_DIR

for d in (OUTPUT_DIR, STATE_DIR, PDF_DIR):
    d.mkdir(parents=True, exist_ok=True)

Entrez.email = EMAIL
if NCBI_API_KEY:
    Entrez.api_key = NCBI_API_KEY

EXCLUDE_DOIS_FILE = Path(__file__).resolve().parent / "exclude_dois.txt"
# DOIs listed here are force-analyzed regardless of score / year window / seen /
# exclude — the manual "I want to analyze these" allowlist (opposite of exclude).
INCLUDE_DOIS_FILE = Path(__file__).resolve().parent / "include_dois.txt"
YEAR_FROM = 2025
YEAR_TO   = 2026

# Minimum confidence score required to write to high_confidence.csv.
# Scoring tiers (recalibrated by the 2026-08 sensitivity study against the 90
# reference papers of include_dois.txt; see the OUTCOME-MODEL block below --
# the added weights shift scores up, so the bar moves up with them):
#   >= 16 : explicit D50/TD50/gamma50 evidence -- almost certainly a model-fit paper
#   10-15 : outcome-model paper (model developed/validated on patient data)
#   6-9   : weak modeling signals (mentions concepts, may not fit)
#   1-5   : incidental vocabulary
#   <= 0  : off-topic / review / editorial / plan comparison
# Measured on the 90 reference papers: threshold 10 accepts 64/90 (71.1%) and
# 20.5% of the PubMed query yield. The previous table with threshold 6 accepted
# 38/90 (42.2%) and 15.1% of the yield.
MIN_CONFIDENCE_SCORE = 10

QUERY = f"""
(
  "tumor control probability"[tiab] OR
  "normal tissue complication probability"[tiab] OR
  "NTCP"[tiab] OR
  "TCP model"[tiab] OR "TCP modeling"[tiab] OR "TCP modelling"[tiab] OR
  "Lyman-Kutcher-Burman"[tiab] OR "Lyman Kutcher Burman"[tiab] OR
  "LKB model"[tiab] OR "LKB-NTCP"[tiab] OR
  "relative seriality"[tiab] OR "seriality model"[tiab] OR
  "equivalent uniform dose"[tiab] OR "gEUD"[tiab] OR "EUD model"[tiab] OR
  "radiobiological model"[tiab] OR "radiobiological modeling"[tiab] OR
  "radiobiological modelling"[tiab] OR
  "dose-response model"[tiab] OR "dose response curve"[tiab] OR
  "dose-volume response"[tiab]
)
AND (
  "Radiotherapy Dosage"[MeSH] OR
  "Radiotherapy"[MeSH] OR
  "Radiation Oncology"[MeSH] OR
  "Radiation Tolerance"[MeSH] OR
  "Radiation Injuries"[MeSH] OR
  "radiotherapy"[tiab] OR "radiation therapy"[tiab]
)
AND ("{YEAR_FROM}"[pdat] : "{YEAR_TO}"[pdat])
AND english[lang]
NOT (
  "FLASH"[tiab] OR
  "177Lu"[tiab] OR "lutetium-177"[tiab] OR "Lu-177"[tiab] OR
  "peptide receptor radionuclide"[tiab] OR "PRRT"[tiab] OR
  "transmission control protocol"[tiab] OR
  "veterinary"[tiab] OR "veterinary medicine"[tiab] OR
  "companion animal"[tiab]
)
""".strip()

BATCH_SIZE   = 200
MAX_RETRIES  = 4
ID_CONVERTER = "https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/"
EUROPEPMC    = "https://www.ebi.ac.uk/europepmc/webservices/rest"

# Elsevier Article Retrieval API (dev.elsevier.com). PMC and Europe PMC read
# the same corpus, so when an article is not in PMC there is no second free
# source of JATS: the only remaining route is the publisher. Elsevier is worth
# the integration here because the 10.1016 journals — Int J Radiat Oncol Biol
# Phys, Radiotherapy and Oncology, Physica Medica, Medical Dosimetry — are most
# of what this query returns, and the API serves XML rather than PDF.
# The key is free; entitlement comes from the institution's subscription, so
# requests must come from the university network or carry an insttoken.
ELSEVIER_API       = "https://api.elsevier.com/content/article/doi/"
# Optional. Set the ELSEVIER_API_KEY environment variable (preferred), or put
# your key in the empty default below. Empty = the Elsevier route is skipped.
ELSEVIER_API_KEY   = os.environ.get(
    "ELSEVIER_API_KEY", "").strip()
ELSEVIER_INSTTOKEN = os.environ.get("ELSEVIER_INSTTOKEN", "").strip()
# Elsevier answers an unentitled request with a ~2 KB metadata stub (title and
# access flags, no body). Anything this short after conversion is treated as
# "no full text" instead of being written to articles/.
MIN_BODY_CHARS     = 500

# Browser-ish UA: some publisher/repository hosts reject the default
# python-requests UA with a 403 even for genuinely free OA PDFs.
HTTP_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
}

# CSV column order
CSV_FIELDS = [
    "pmid", "doi", "doi_link", "year", "journal", "title",
    "d50_score", "signals",
    "abstract", "mesh_terms", "keywords", "pub_types",
    "pmcid",
    # Full-text acquisition: prefer structured XML (+ images); PDF is fallback.
    "xml_path", "images_dir", "n_images", "fulltext_source",
    "pdf_path", "pdf_source",
    "fetched_at",
]

# Figure images (incl. the dose-response curve graphics needed for the
# image-based extraction step) are served from the PMC CDN under opaque hash
# paths that must be scraped off the rendered article page — NCBI retired the
# legacy OA .tar.gz packages and /bin/ image paths in the 2024-25 migration.
PMC_ARTICLE_BASE = "https://pmc.ncbi.nlm.nih.gov/articles"
_BLOB_RE = re.compile(
    r"https://cdn\.ncbi\.nlm\.nih\.gov/pmc/blobs/[^\"')\s]+?"
    r"\.(?:jpg|jpeg|png|gif|tif|tiff)",
    re.I,
)


# ============================================================
# SCORING — D50 / dose-response evidence
# ============================================================
SCORING_PATTERNS = [
    # === STRONG: explicit D50-class fitted parameters ===
    (r'\b(?:TD50|TCD50|NTCP50|TCP50|EUD50|ED50)\b',                 5, 'D50-class parameter'),
    (r'\bD\s*50\b',                                                 4, 'D50 mention'),
    (r'\b(?:γ50|gamma[\s_\-]?50|γ_?fifty)\b',                       5, 'γ50 slope parameter'),

    # === STRONG: named classical models ===
    (r'Lyman[\s\-]?Kutcher[\s\-]?Burman|\bLKB\s+model\b|\bLKB[\s\-]NTCP\b', 4, 'Lyman-Kutcher-Burman'),
    (r'relative\s+seriality|\bseriality\s+model\b|Källman|Kallman', 4, 'seriality / Källman model'),
    (r'\bPoisson[\s\-]?based\s+(?:TCP|model)|Poisson\s+TCP',        3, 'Poisson TCP model'),
    (r'\blogit\s+model\b|\bprobit\s+model\b|logistic\s+dose[\s\-]response', 3, 'logit/probit dose-response'),

    # === MEDIUM: fitting language ===
    (r'best[\s\-]?fit(?:ted|ting)?\s+parameter',                    3, 'best-fit parameters'),
    (r'fitted\s+(?:NTCP|TCP|LKB|logistic|probit|model)',            3, 'fitted model'),
    (r'maximum[\s\-]likelihood\s+(?:fit|estimation|method)',        2, 'MLE fitting'),
    (r'\bbootstrap(?:ped|ping)?\s+(?:confidence|parameter|fit)',    1, 'bootstrap CI'),

    # === MEDIUM: radiobiological building blocks ===
    (r'equivalent\s+uniform\s+dose|\bgEUD\b',                       2, 'EUD/gEUD'),
    (r'\bα/β\b|alpha[\s/]+beta\s+ratio|linear[\s\-]quadratic',      2, 'α/β or LQ model'),
    (r'biologically\s+effective\s+dose|\bBED\b',                    1, 'BED'),
    (r'isoeffective\s+dose|isoeffect',                              1, 'isoeffective dose'),
    (r'volume[\s\-]effect\s+parameter|\bn\s+parameter\b|\bm\s+parameter\b', 2, 'LKB n/m parameter'),

    # === WEAK: dose-response language ===
    (r'dose[\s\-]response\s+(?:curve|relationship|model|analysis|function)', 2, 'dose-response curve/model'),
    (r'sigmoid(?:al)?\s+(?:dose|response|curve)',                   1, 'sigmoidal curve'),

    # === OUTCOME-MODEL LANGUAGE: papers that fit a dose-response model to
    # patient outcome data but report the fitted parameters only in the full
    # text. They dominated the false negatives of the 90-paper reference set
    # (33 of them scored exactly zero), because modern NTCP papers describe the
    # model rather than name its parameters in the abstract. Weights are small
    # on their own: it takes two or three of these to clear the threshold, so a
    # passing mention of "logistic regression" cannot carry a paper by itself.
    (r'\b(?:NTCP|TCP)\s+model(?:s|ing|ling)?\b',                    3, 'NTCP/TCP model'),
    (r'\b(?:develop|deriv|train|build|construct|establish)\w*\s+(?:\w+\s+){0,3}'
     r'(?:NTCP|TCP|normal\s+tissue\s+complication\s+probability|dose[\s\-]response|'
     r'predictive|prediction)\s+model',                             3, 'model development'),
    (r'\b(?:external|internal|temporal|independent)\w*\s+(?:ly\s+)?validat\w+|'
     r'model\s+(?:was|were)\s+(?:externally\s+)?validated|'
     r'validat\w+\s+(?:the\s+)?(?:NTCP|TCP|model)',                 2, 'model validation'),
    (r'\brecalibrat\w+|\brefit(?:ted|ting)?\b|\bmodel\s+updating\b', 2, 'model recalibration'),
    (r'\b(?:model|models|curve)\b[^.]{0,60}\b(?:was|were)\s+fit(?:ted)?\s+to\b|'
     r'\bfit(?:ted)?\s+to\s+the\s+(?:data|observed|clinical)',      3, 'model fitted to data'),
    (r'\bLyman\b',                                                  3, 'Lyman model'),
    (r'dose[\s\-]volume\s+(?:response|effect|relationship|analysis|modell?ing)',
                                                                    3, 'dose-volume response/effect'),
    (r'\bQUANTEC\b',                                                2, 'QUANTEC'),
    (r'\bTD\s?50?/5\b|\btolerance\s+dose\b',                        2, 'tolerance dose TD5/5'),
    (r'\b(?:multivariab\w+|multivariate)\b[^.]{0,60}\b(?:logistic|regression|model|analysis)\b',
                                                                    1, 'multivariable model'),
    (r'\blogistic\s+regression\b',                                  1, 'logistic regression'),
    (r'model[\s\-]based\s+(?:selection|patient\s+selection|approach)|'
     r'\b(?:Δ|delta[\s\-]?)NTCP\b|NTCP\s+(?:reduction|difference)', 2, 'model-based selection / dNTCP'),

    # === NEGATIVE: publication types unlikely to fit models ===
    (r'\bsystematic\s+review\b|\bmeta[\s\-]?analysis\b|\bnarrative\s+review\b|\bscoping\s+review\b', -3, 'review'),
    (r'\bcase\s+report\b|\bcase\s+series\b',                       -3, 'case report'),
    (r'\b(?:editorial|commentary|letter\s+to\s+the\s+editor|corrigendum|erratum)\b', -4, 'editorial/letter'),
    (r'\bstudy\s+protocol\b|\btrial\s+protocol\b',                 -2, 'protocol'),

    # === NEGATIVE: treatment-plan comparison / dosimetric-evaluation papers ===
    # These use radiobiological metrics (gEUD, NTCP, BED) only as plan-quality
    # scores to compare delivery techniques; they do NOT fit dose-response
    # models or report fitted parameters (D50/TD50/γ50/m/n). Penalised so they
    # fall below threshold UNLESS genuine model-fitting signals also fire (see
    # the model-fit rescue in score_text()).
    (r'dosimetric(?:ally)?\s+(?:and\s+radiobiolog\w+\s+)?(?:compar|evaluat)', -4, 'plan: dosimetric comparison/eval'),
    (r'\bplan\s+(?:comparison|robustness|quality)\b|treatment\s+delivery\s+efficiency', -4, 'plan: comparison/robustness'),
    (r'auto[\s\-]?planning|knowledge[\s\-]based\s+planning|multicriteri\w*\s+optimi', -5, 'plan: auto/KBP planning'),
    (r'biological\s+optimization|gEUD\s+(?:objective|optimizer|based\s+(?:plan|VMAT))|photon\s+optimizer', -6, 'plan: biological-optimization plan'),
    (r'comparison\s+of\s+(?:interstitial\s+)?(?:high[\s\-]dose[\s\-]rate\s+)?brachytherapy\s+and\s+(?:stereotactic|SBRT)', -5, 'plan: brachy-vs-SBRT comparison'),
    (r'comparative\s+analysis\s+of\b(?=.{0,80}(?:arc therapy|VMAT|DCAT|tomotherapy))', -4, 'plan: technique comparative analysis'),

    # === NEGATIVE: off-scope (not radiotherapy dose-response modeling) ===
    (r'atomic\s+bomb|Chernobyl|nuclear\s+power\s+plant|life\s+span\s+study', -8, 'off-scope: radiation epidemiology'),
    (r'heterotopic\s+ossification',                                -8, 'off-scope: benign HO prophylaxis'),
    (r'\bveterinary\b|\bveterinary\s+(?:medicine|oncology|radiotherapy|practice|patient)\b',
                                                                   -8, 'off-scope: veterinary medicine'),
]

# Signals that a paper GENUINELY fits a dose-response model. If any of these
# fire, the plan-comparison penalties above are waived (but off-scope ones are
# not), so real NTCP/TCP-modeling papers are never dropped by the plan filter.
MODEL_FIT_PATTERNS = [
    r'\b(?:NTCP|TCP)\s+model(?:ing|ling)?\b',
    r'dose[\s\-](?:response|effect)\s+(?:curve|relationship|modell?ing)',
    r'parameter\s+estimat',
    r'\bNTCP\s+analysis\b',
    r'\b(?:TD50|TCD50|NTCP50|TCP50|EUD50|ED50)\b',
    r'\b(?:γ50|gamma[\s_\-]?50)\b',
    r'Lyman[\s\-]?Kutcher[\s\-]?Burman|\bLKB\s+model\b',
    r'relative\s+seriality|\bseriality\s+model\b|Källman|Kallman',
    r'best[\s\-]?fit(?:ted|ting)?\s+parameter|fitted\s+(?:NTCP|TCP|LKB|logistic|probit|model)',
    r'maximum[\s\-]likelihood\s+(?:fit|estimation)',
]

# Labels (from SCORING_PATTERNS above) that count as "plan-comparison" penalties
# eligible to be waived when a model-fit signal is present.
_PLAN_PENALTY_LABELS = {
    'plan: dosimetric comparison/eval',
    'plan: comparison/robustness',
    'plan: auto/KBP planning',
    'plan: biological-optimization plan',
    'plan: brachy-vs-SBRT comparison',
    'plan: technique comparative analysis',
}


def score_text(text: str) -> tuple[int, str]:
    """Score a title+abstract blob. Returns (score, pipe-separated signal labels).

    Plan-comparison penalties (labels in _PLAN_PENALTY_LABELS) are waived when
    the text shows a genuine dose-response MODEL-FIT signal, so true NTCP/TCP
    modeling papers are not dropped just for mentioning a technique comparison.
    Off-scope penalties (epidemiology / benign indications) are never waived.
    """
    if not text:
        return 0, ""

    has_model_fit = any(re.search(p, text, flags=re.IGNORECASE)
                        for p in MODEL_FIT_PATTERNS)

    total = 0
    signals = []
    for pat, weight, label in SCORING_PATTERNS:
        matches = re.findall(pat, text, flags=re.IGNORECASE)
        if not matches:
            continue
        # Waive plan-comparison penalties for genuine model-fit papers.
        if has_model_fit and label in _PLAN_PENALTY_LABELS:
            signals.append(f"+0×{len(matches)} {label} (waived: model-fit present)")
            continue
        total += weight * len(matches)
        signals.append(f"{weight:+d}×{len(matches)} {label}")
    return total, " | ".join(signals)


# ============================================================
# STATE FILES (replace SQLite)
# ============================================================
def load_seen_pmids() -> set[str]:
    if not SEEN_PMIDS.exists():
        return set()
    return {ln.strip() for ln in SEEN_PMIDS.read_text(encoding="utf-8").splitlines()
            if ln.strip()}


def append_seen_pmids(pmids) -> None:
    pmids = list(pmids)
    if not pmids:
        return
    with SEEN_PMIDS.open("a", encoding="utf-8") as f:
        for p in pmids:
            f.write(f"{p}\n")


def load_existing_csv_pmids() -> set[str]:
    """Defensive: also dedupe against PMIDs already in the output CSV."""
    if not HIGH_CONF_CSV.exists():
        return set()
    with HIGH_CONF_CSV.open("r", encoding="utf-8") as f:
        return {row["pmid"] for row in csv.DictReader(f) if row.get("pmid")}


def load_existing_csv_dois() -> set[str]:
    """Lowercased DOIs already in the output CSV, in the same normalised form
    _load_doi_list() returns, so the two can be compared directly."""
    if not HIGH_CONF_CSV.exists():
        return set()
    with HIGH_CONF_CSV.open("r", encoding="utf-8") as f:
        return {(row.get("doi") or "").strip().lower()
                for row in csv.DictReader(f) if row.get("doi")}


def load_last_run() -> str | None:
    if not LAST_RUN.exists():
        return None
    txt = LAST_RUN.read_text(encoding="utf-8").strip()
    return txt or None


def save_last_run(iso_ts: str) -> None:
    LAST_RUN.write_text(iso_ts, encoding="utf-8")


# ============================================================
# CSV OUTPUT
# ============================================================
def append_to_csv(articles: list[dict]) -> None:
    """Append high-confidence rows to the output CSV (write header if new)."""
    if not articles:
        return
    new_file = not HIGH_CONF_CSV.exists()
    with HIGH_CONF_CSV.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        if new_file:
            w.writeheader()
        for a in articles:
            doi = a.get("doi", "") or ""
            row = dict(a)
            row["doi_link"] = f"https://doi.org/{doi}" if doi else ""
            w.writerow(row)


def update_csv_pdf_paths(updates: dict[str, dict]) -> None:
    """Rewrite the CSV applying full-text acquisition updates per PMID
    (pmcid, xml_path, images_dir, n_images, fulltext_source, pdf_path,
    pdf_source)."""
    if not updates or not HIGH_CONF_CSV.exists():
        return
    _apply_keys = ("pmcid", "xml_path", "images_dir", "n_images",
                   "fulltext_source", "pdf_path", "pdf_source")
    with HIGH_CONF_CSV.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        upd = updates.get(r["pmid"])
        if upd:
            for key in _apply_keys:
                if key in upd:
                    r[key] = upd[key]
    with HIGH_CONF_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


# ============================================================
# PUBMED SEARCH
# ============================================================
def esearch_retry(**kwargs):
    for attempt in range(MAX_RETRIES):
        try:
            handle = Entrez.esearch(db="pubmed", **kwargs)
            result = Entrez.read(handle)
            handle.close()
            return result
        except RuntimeError as e:
            if attempt == MAX_RETRIES - 1:
                raise
            wait = 5 * (attempt + 1)
            print(f"  esearch failed ({e}); retrying in {wait}s...")
            time.sleep(wait)


def search_pmids(query: str) -> list[str]:
    result = esearch_retry(term=query, retmax=0, usehistory="y")
    count = int(result["Count"])
    print(f"Query matches {count} articles")
    if count == 0:
        return []
    if count <= 10000:
        return esearch_retry(term=query, retmax=count)["IdList"]
    webenv, qk = result["WebEnv"], result["QueryKey"]
    pmids = []
    for start in range(0, count, 10000):
        batch = esearch_retry(term=query, retstart=start, retmax=10000,
                              webenv=webenv, query_key=qk, usehistory="y")
        pmids.extend(batch["IdList"])
        time.sleep(0.2)
    return pmids


# ============================================================
# PARSE METADATA
# ============================================================
def parse_record(article: dict) -> dict | None:
    try:
        medline = article["MedlineCitation"]
        art = medline["Article"]
        pmid = str(medline["PMID"])

        title = str(art.get("ArticleTitle", ""))
        abs_parts = art.get("Abstract", {}).get("AbstractText", [])
        abstract = " ".join(
            (f"{p.attributes.get('Label', '')}: {p}".strip(": ")
             if hasattr(p, "attributes") else str(p))
            for p in abs_parts
        ).strip()

        journal = art.get("Journal", {}).get("Title", "")
        pub_date = art.get("Journal", {}).get("JournalIssue", {}).get("PubDate", {})
        year = int(pub_date["Year"]) if pub_date.get("Year", "").isdigit() else None

        mesh = [str(m["DescriptorName"]) for m in medline.get("MeshHeadingList", [])]
        keywords = [str(k) for kl in medline.get("KeywordList", []) for k in kl]
        pub_types = [str(pt) for pt in art.get("PublicationTypeList", [])]

        doi = ""
        for aid in article.get("PubmedData", {}).get("ArticleIdList", []):
            if aid.attributes.get("IdType") == "doi":
                doi = str(aid); break

        d50_score, signals = score_text(f"{title} {abstract}")

        return {
            "pmid": pmid, "title": title, "abstract": abstract,
            "journal": journal, "year": year,
            "mesh_terms": "|".join(mesh),
            "keywords":   "|".join(keywords),
            "pub_types":  "|".join(pub_types),
            "doi": doi,
            "d50_score": d50_score,
            "signals": signals,
            "pmcid": "",
            "pdf_path": "",
            "pdf_source": "",
        }
    except Exception as e:
        print(f"  Failed to parse record: {e}")
        return None


def fetch_metadata(pmids: list[str]) -> list[dict]:
    """Fetch and parse PubMed metadata for a list of PMIDs. Returns scored dicts."""
    fetched = []
    total = len(pmids)
    for i in range(0, total, BATCH_SIZE):
        batch = pmids[i:i + BATCH_SIZE]
        print(f"Fetching metadata {i+1}-{i+len(batch)} of {total}...")
        try:
            handle = Entrez.efetch(db="pubmed", id=",".join(batch),
                                   rettype="medline", retmode="xml")
            records = Entrez.read(handle)
            handle.close()
        except Exception as e:
            print(f"  Batch failed: {e}. Sleeping 10s, skipping.")
            time.sleep(10)
            continue

        for art in records.get("PubmedArticle", []):
            parsed = parse_record(art)
            if parsed:
                parsed["fetched_at"] = datetime.utcnow().isoformat()
                fetched.append(parsed)
        time.sleep(0.15)
    return fetched


def filter_high_confidence(articles: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split into (high, low) by MIN_CONFIDENCE_SCORE."""
    high, low = [], []
    for a in articles:
        (high if a["d50_score"] >= MIN_CONFIDENCE_SCORE else low).append(a)
    return high, low


def print_score_summary(articles: list[dict]) -> None:
    buckets = {"≥8 strong D50": 0, "5-7 likely fit": 0,
               "1-4 weak signals": 0, "0 no signals": 0, "<0 review/editorial": 0}
    for a in articles:
        s = a["d50_score"]
        if   s >= 8: buckets["≥8 strong D50"] += 1
        elif s >= 5: buckets["5-7 likely fit"] += 1
        elif s >= 1: buckets["1-4 weak signals"] += 1
        elif s == 0: buckets["0 no signals"] += 1
        else:        buckets["<0 review/editorial"] += 1
    print("Score distribution:")
    for k, v in buckets.items():
        print(f"  {v:4d}  {k}")


# ============================================================
# PMID → PMCID MAPPING
# ============================================================
def pmids_to_pmcids(pmids: list[str]) -> dict[str, str]:
    mapping = {}
    for i in range(0, len(pmids), 200):
        batch = pmids[i:i + 200]
        params = {"ids": ",".join(batch), "format": "json",
                  "tool": "tcp_classifier", "email": EMAIL}
        if NCBI_API_KEY:
            params["api_key"] = NCBI_API_KEY
        try:
            r = requests.get(ID_CONVERTER, params=params, timeout=30)
            r.raise_for_status()
            for rec in r.json().get("records", []):
                if rec.get("pmid") and rec.get("pmcid"):
                    # idconv returns pmid as an int; article pmids are strings,
                    # so cast or every later .get(pmid) lookup misses.
                    mapping[str(rec["pmid"])] = rec["pmcid"]
        except Exception as e:
            print(f"  ID converter failed at batch {i}: {e}")
        time.sleep(0.2)
    return mapping


# ============================================================
# FULL-TEXT XML + IMAGES (structured text, preferred over PDF)
# ============================================================
# Open-access articles expose a clean JATS full-text XML, far easier to parse
# than re-deriving text from a PDF, plus figure images we can OCR / check for a
# dose-response curve downstream. Acquisition routes (verified working June
# 2026 — the legacy OA .tar.gz / FTP packages were retired in the PMC
# migration):
#   XML    : biopython efetch(db=pmc, full)  →  Europe PMC fullTextXML
#   images : scrape the PMC article page for cdn.ncbi.nlm.nih.gov/pmc/blobs URLs
#   PDF    : existing PDF sources, fallback only for non-OA / paywalled articles
def fetch_pmc_images(pmcid: str, img_dir: Path) -> int:
    """Download an OA article's figure images by scraping the rendered PMC
    article page for its CDN blob URLs. Returns the number of images saved.

    The blob URLs carry opaque hash path segments that cannot be derived from
    the XML <graphic> hrefs, so the article HTML is the only reliable map."""
    try:
        r = requests.get(f"{PMC_ARTICLE_BASE}/{pmcid}/",
                         headers=HTTP_HEADERS, timeout=60)
        if r.status_code != 200:
            return 0
        urls = sorted(set(_BLOB_RE.findall(r.text)))
    except Exception as e:
        print(f"    image page fetch failed: {e}")
        return 0
    if not urls:
        return 0
    img_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for u in urls:
        try:
            ir = requests.get(u, headers=HTTP_HEADERS, timeout=60)
            if (ir.status_code == 200
                    and ir.headers.get("content-type", "").startswith("image")):
                (img_dir / u.split("/")[-1]).write_bytes(ir.content)
                n += 1
        except Exception:
            continue
        time.sleep(0.1)
    return n


def fetch_pmc_xml_biopython(pmcid: str) -> str | None:
    """Fetch full-text XML via biopython Entrez.efetch(db='pmc').

    Only OA articles return a real <body>; for others PMC returns front-matter
    only, which we reject (return None) so the caller falls through to PDF."""
    numeric = pmcid.replace("PMC", "").strip()
    if not numeric:
        return None
    for attempt in range(MAX_RETRIES):
        try:
            handle = Entrez.efetch(db="pmc", id=numeric,
                                   rettype="full", retmode="xml")
            data = handle.read()
            handle.close()
            if isinstance(data, bytes):
                data = data.decode("utf-8", "replace")
            return data if "<body" in data.lower() else None
        except Exception as e:
            if attempt == MAX_RETRIES - 1:
                print(f"    biopython efetch failed: {e}")
                return None
            time.sleep(3 * (attempt + 1))
    return None


def try_europepmc_xml(pmcid: str) -> str | None:
    """Europe PMC full-text XML endpoint (covers many in-PMC articles)."""
    try:
        r = requests.get(f"{EUROPEPMC}/{pmcid}/fullTextXML",
                         headers=HTTP_HEADERS, timeout=60)
        if r.status_code != 200 or "<body" not in r.text.lower():
            return None
        return r.text
    except Exception:
        return None


# Entitlement refusals seen so far in this run. When the key carries no
# text-mining entitlement, Elsevier refuses every article in exactly the same
# way, so there is nothing to learn from asking about the sixty-ninth one. The
# route switches itself off after a few identical refusals instead of spending
# one request per article to be told the same thing.
_elsevier_denials = 0
ELSEVIER_DENIAL_LIMIT = 3


def fetch_elsevier_xml(doi: str) -> str | None:
    """Raw Elsevier full-text XML for a DOI, or None.

    404 means Elsevier holds no full text for the DOI. 401 and 403 mean the
    request was refused, and the body says which of two very different things
    happened. AUTHENTICATION_ERROR is an account-level refusal: the key is
    valid, but it is not entitled to the article retrieval service, which is
    granted by a text and data mining agreement and not by an ordinary
    subscription. Any other refusal is article-level, meaning the subscription
    does not cover that particular title or year. Nothing is retried, since
    both are permanent for this run."""
    global _elsevier_denials
    if not ELSEVIER_API_KEY or _elsevier_denials >= ELSEVIER_DENIAL_LIMIT:
        return None
    headers = {"Accept": "text/xml", "X-ELS-APIKey": ELSEVIER_API_KEY}
    if ELSEVIER_INSTTOKEN:
        headers["X-ELS-Insttoken"] = ELSEVIER_INSTTOKEN
    try:
        r = requests.get(ELSEVIER_API + doi, headers=headers, timeout=60)
    except Exception as e:
        print(f"    Elsevier request failed: {e}")
        return None
    if r.status_code == 200:
        return r.text
    if r.status_code in (401, 403):
        _elsevier_denials += 1
        if "AUTHENTICATION_ERROR" in r.text:
            print(f"    Elsevier HTTP {r.status_code}: the key is not entitled to "
                  f"article retrieval (text and data mining agreement missing)")
        else:
            print(f"    Elsevier HTTP {r.status_code}: this article is outside "
                  f"the subscription")
        if _elsevier_denials == ELSEVIER_DENIAL_LIMIT:
            print(f"    {ELSEVIER_DENIAL_LIMIT} refusals in a row, skipping the "
                  f"Elsevier route for the rest of this run")
    else:
        print(f"    Elsevier HTTP {r.status_code}")
    return None


# ─── Elsevier → JATS ────────────────────────────────────────────────────────
# Elsevier does not serve JATS: its body is ce:para / ce:section-title and its
# tables are CALS row/entry. The extraction stage (xml_extraction.parse_jats)
# matches JATS local names, so raw Elsevier XML would parse to empty prose.
# These helpers rewrite the body into the minimal JATS that parser reads, which
# keeps every downstream stage unaware of where an article came from.
def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _children_local(el, name: str) -> list:
    return [c for c in el if _local(c.tag) == name]


def _first_local(root, name: str):
    for el in root.iter():
        if _local(el.tag) == name:
            return el
    return None


def _el_text(el) -> str:
    return " ".join("".join(el.itertext()).split())


def _convert_table(src, out) -> None:
    """Elsevier CALS table → the <table-wrap>/<tr>/<td> shape that
    _render_table_wrap() in xml_extraction.py renders."""
    tw = ET.SubElement(out, "table-wrap")
    label = _first_local(src, "label")
    if label is not None:
        ET.SubElement(tw, "label").text = _el_text(label)
    cap = _first_local(src, "caption")
    if cap is not None:
        ET.SubElement(ET.SubElement(tw, "caption"), "p").text = _el_text(cap)
    table = ET.SubElement(tw, "table")
    for row in (el for el in src.iter() if _local(el.tag) == "row"):
        tr = ET.SubElement(table, "tr")
        for entry in (c for c in row if _local(c.tag) == "entry"):
            ET.SubElement(tr, "td").text = _el_text(entry)


def _convert_section(src, out) -> None:
    sec = ET.SubElement(out, "sec")
    title = next(iter(_children_local(src, "section-title")), None)
    if title is not None:
        ET.SubElement(sec, "title").text = _el_text(title)
    for child in src:
        name = _local(child.tag)
        if name in ("para", "simple-para"):
            ET.SubElement(sec, "p").text = _el_text(child)
        elif name == "section":
            _convert_section(child, sec)
        elif name == "table":
            _convert_table(child, sec)
        elif name == "figure":
            # Emitted as prose, not as <fig>: parse_jats drops <fig> content
            # because PMC figures reach the model as OCR'd images instead.
            # Elsevier gives us no images, so the caption — often where a
            # fitted D50 is quoted — would be lost entirely inside a <fig>.
            label = next(iter(_children_local(child, "label")), None)
            cap = next(iter(_children_local(child, "caption")), None)
            text = " ".join(_el_text(e) for e in (label, cap) if e is not None)
            if text:
                ET.SubElement(sec, "p").text = text


def elsevier_to_jats(raw: str) -> str | None:
    """Elsevier full-text XML → minimal JATS, or None when there is no body.

    Only what parse_jats() reads is produced: article title, abstract, and a
    <body> of <sec>/<title>/<p> with <table-wrap> tables."""
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        print(f"    Elsevier XML did not parse: {e}")
        return None

    src_body = _first_local(root, "sections") or _first_local(root, "body")
    if src_body is None:
        return None

    art = ET.Element("article")
    meta = ET.SubElement(ET.SubElement(art, "front"), "article-meta")
    title = _first_local(root, "title")
    if title is not None:
        tg = ET.SubElement(meta, "title-group")
        ET.SubElement(tg, "article-title").text = _el_text(title)
    for ab in (el for el in root.iter() if _local(el.tag) == "abstract"):
        # Skip the graphical abstract: a figure caption, not prose.
        if "graphical" in (ab.get("class") or "").lower():
            continue
        out_ab = ET.SubElement(meta, "abstract")
        for para in (e for e in ab.iter()
                     if _local(e.tag) in ("para", "simple-para")):
            ET.SubElement(out_ab, "p").text = _el_text(para)
        break
    if _first_local(art, "abstract") is None:
        desc = _first_local(root, "description")   # dc:description fallback
        if desc is not None:
            ET.SubElement(ET.SubElement(meta, "abstract"), "p").text = _el_text(desc)

    body = ET.SubElement(art, "body")
    sections = _children_local(src_body, "section")
    if sections:
        for sec in sections:
            _convert_section(sec, body)
    else:
        # Unsectioned article: keep every paragraph rather than lose the body.
        sec = ET.SubElement(body, "sec")
        for para in (e for e in src_body.iter()
                     if _local(e.tag) in ("para", "simple-para")):
            ET.SubElement(sec, "p").text = _el_text(para)

    prose = "".join(e.text or "" for e in body.iter() if _local(e.tag) == "p")
    if len(prose) < MIN_BODY_CHARS:
        return None
    return ET.tostring(art, encoding="unicode")


def fetch_fulltext(articles: list[dict]) -> tuple[int, dict[str, dict]]:
    """Acquire structured full-text XML (+ figure images) for each article.

    Routes, in order: PMC → Europe PMC → Elsevier (10.1016 DOIs, only when
    ELSEVIER_API_KEY is set). Articles none of them can serve are marked
    fulltext_source='none' and left for the curator; no PDF is downloaded.

    Called with freshly accepted articles by main(), and with the articles a
    previous run left at 'none' by run_backfill().

    Returns (n_xml_obtained, {pmid: {pmcid, xml_path, images_dir, n_images,
    fulltext_source}})."""
    if not articles:
        return 0, {}

    # A refusal in a previous batch says nothing about this one, and an
    # entitlement granted between runs has to be able to take effect.
    global _elsevier_denials
    _elsevier_denials = 0

    pmids = [a["pmid"] for a in articles]
    print(f"Mapping {len(pmids)} PMIDs to PMCIDs...")
    pmid_to_pmcid = pmids_to_pmcids(pmids)
    print(f"  {len(pmid_to_pmcid)} in PMC, "
          f"{len(pmids) - len(pmid_to_pmcid)} not in PMC")

    updates: dict[str, dict] = {}
    n_xml = 0
    stats = {"xml_biopython": 0, "xml_europepmc": 0, "xml_elsevier": 0,
             "cached": 0, "none": 0}

    for art in articles:
        pmid = art["pmid"]
        doi = art.get("doi", "") or ""
        pmcid = pmid_to_pmcid.get(pmid, "")
        upd = {"pmcid": pmcid}
        updates[pmid] = upd

        xml_path = PDF_DIR / f"PMID_{pmid}.xml"
        img_dir = PDF_DIR / f"PMID_{pmid}_img"

        # Cached XML from a previous run
        if xml_path.exists() and xml_path.stat().st_size > 500:
            upd["xml_path"] = str(xml_path.relative_to(OUTPUT_DIR))
            if img_dir.exists():
                upd["images_dir"] = str(img_dir.relative_to(OUTPUT_DIR))
                upd["n_images"] = sum(1 for _ in img_dir.glob("*"))
            upd["fulltext_source"] = "cached"
            stats["cached"] += 1
            n_xml += 1
            continue

        tag = pmcid if pmcid else f"DOI:{doi or 'none'}"
        print(f"  PMID {pmid} ({tag}) [score={art['d50_score']}]")

        xml_text = None
        source = None
        n_images = 0

        if pmcid:
            # XML: biopython efetch first (as requested), Europe PMC fallback
            xml_text = fetch_pmc_xml_biopython(pmcid)
            if xml_text:
                source = "xml_biopython"
            else:
                xml_text = try_europepmc_xml(pmcid)
                if xml_text:
                    source = "xml_europepmc"
            if xml_text:
                xml_path.write_text(xml_text, encoding="utf-8")
                # Figure images (incl. dose-response curves) for OCR / curve check
                n_images = fetch_pmc_images(pmcid, img_dir)

        # Publisher route for what PMC does not hold. No images: figure files
        # need a separate entitlement, so the captions are folded into the
        # prose by elsevier_to_jats() instead.
        if not xml_text and doi.startswith("10.1016") and ELSEVIER_API_KEY:
            raw = fetch_elsevier_xml(doi)
            xml_text = elsevier_to_jats(raw) if raw else None
            if xml_text:
                source = "xml_elsevier"
                xml_path.write_text(xml_text, encoding="utf-8")
            elif raw:
                print("    Elsevier returned metadata only (no body)")

        if source:
            upd["xml_path"] = str(xml_path.relative_to(OUTPUT_DIR))
            if n_images:
                upd["images_dir"] = str(img_dir.relative_to(OUTPUT_DIR))
                upd["n_images"] = n_images
            upd["fulltext_source"] = source
            stats[source] += 1
            n_xml += 1
            print(f"    -> saved XML via {source} ({n_images} image(s))")
            time.sleep(0.4)
            continue

        # ── No OA XML available — skip (XML-only policy; non-OA dropped) ──
        upd["fulltext_source"] = "none"
        stats["none"] += 1
        print("    -> no OA full-text XML (non-OA / paywalled) — skipped")
        time.sleep(0.3)

    print("\nFull-text source breakdown:")
    for k, v in stats.items():
        print(f"  {v:4d}  {k}")
    return n_xml, updates


# ============================================================
# BACKFILL — second pass over articles left without full text
# ============================================================
# main() only fetches full text for the articles a run has just accepted, so an
# article marked fulltext_source='none' would stay that way for good. The
# backfill feeds those rows back through fetch_fulltext(), which is worth doing
# for two reasons: funded author manuscripts enter PMC after their 12-month
# embargo, and a newly configured ELSEVIER_API_KEY applies retroactively.
def load_missing_fulltext() -> list[dict]:
    """CSV rows with no full text. The CSV is append-only, so one PMID owns
    several rows (one per run) and the last one carries the current state."""
    if not HIGH_CONF_CSV.exists():
        return []
    latest: dict[str, dict] = {}
    with HIGH_CONF_CSV.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("pmid"):
                latest[row["pmid"]] = row
    return [r for r in latest.values()
            if (r.get("fulltext_source") or "none") == "none"]


def run_backfill() -> int:
    """Retry full-text acquisition for every article still marked 'none'."""
    pending = load_missing_fulltext()
    if not pending:
        print("\nBackfill: every article in the CSV already has full text.")
        return 0
    n_elsevier = sum(1 for a in pending if (a.get("doi") or "").startswith("10.1016"))
    print(f"\n{'=' * 50}\nBackfill: {len(pending)} article(s) without full text "
          f"({n_elsevier} of them Elsevier DOIs)")
    if n_elsevier and not ELSEVIER_API_KEY:
        print("  ELSEVIER_API_KEY not set — those are PMC-only this run "
              "(free key at dev.elsevier.com; entitlement needs the campus "
              "network or ELSEVIER_INSTTOKEN)")
    downloaded, updates = fetch_fulltext(pending)
    if updates:
        update_csv_pdf_paths(updates)
    print(f"  Backfill recovered {downloaded} of {len(pending)} article(s).")
    return downloaded


# ============================================================
# DOI-LIST HELPERS (exclude + include)
# ============================================================
def _load_doi_list(path: Path) -> list[str]:
    """Read a DOI-list file: one DOI per line, blank lines and '#' comments
    ignored, doi.org URL prefixes stripped. Internal whitespace is collapsed so
    a typo like '10.3390/ cancers14143422' still resolves. Returns lowercased
    DOIs."""
    if not path.exists():
        return []
    dois = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            for prefix in ("https://doi.org/", "http://doi.org/",
                           "https://dx.doi.org/", "http://dx.doi.org/"):
                if line.startswith(prefix):
                    line = line[len(prefix):]
                    break
            dois.append("".join(line.split()).lower())
    return dois


def load_exclude_dois() -> list[str]:
    return _load_doi_list(EXCLUDE_DOIS_FILE)


def load_include_dois() -> list[str]:
    return _load_doi_list(INCLUDE_DOIS_FILE)


def dois_to_pmids(dois: list[str]) -> set[str]:
    """DOIs -> set of PMIDs (in-PMC only; used for the exclude list)."""
    pmids = set()
    for i in range(0, len(dois), 200):
        batch = dois[i:i + 200]
        params = {"ids": ",".join(batch), "format": "json",
                  "tool": "tcp_classifier", "email": EMAIL}
        if NCBI_API_KEY:
            params["api_key"] = NCBI_API_KEY
        try:
            r = requests.get(ID_CONVERTER, params=params, timeout=30)
            r.raise_for_status()
            for rec in r.json().get("records", []):
                if rec.get("pmid"):
                    pmids.add(str(rec["pmid"]))
        except Exception as e:
            print(f"  DOI->PMID lookup failed at batch {i}: {e}")
        time.sleep(0.2)
    return pmids


def resolve_dois_to_pmids(dois: list[str]) -> dict[str, str]:
    """Map DOIs -> PMIDs as completely as possible, returning {doi: pmid}.

    The idconv service only knows DOIs for articles that are in PubMed Central,
    so it misses older paywalled papers. For any DOI it can't resolve we fall
    back to a PubMed esearch on the [AID] field, which finds the PMID even when
    the article isn't in PMC. The DOI is quoted so literal parentheses (common in
    older Elsevier DOIs, e.g. S0360-3016(02)02915-2) aren't parsed as grouping."""
    mapping: dict[str, str] = {}
    # 1) idconv — fast, batched, covers in-PMC articles
    for i in range(0, len(dois), 200):
        batch = dois[i:i + 200]
        params = {"ids": ",".join(batch), "format": "json",
                  "tool": "tcp_classifier", "email": EMAIL}
        if NCBI_API_KEY:
            params["api_key"] = NCBI_API_KEY
        try:
            r = requests.get(ID_CONVERTER, params=params, timeout=30)
            r.raise_for_status()
            for rec in r.json().get("records", []):
                if rec.get("doi") and rec.get("pmid"):
                    mapping[str(rec["doi"]).lower()] = str(rec["pmid"])
        except Exception as e:
            print(f"  DOI->PMID idconv failed at batch {i}: {e}")
        time.sleep(0.2)
    # 2) esearch fallback for DOIs idconv missed (PubMed-but-not-PMC)
    missing = [d for d in dois if d not in mapping]
    for doi in missing:
        try:
            res = esearch_retry(term=f'"{doi}"[AID]', retmax=1)
            ids = res.get("IdList", []) if res else []
            if ids:
                mapping[doi] = str(ids[0])
        except Exception as e:
            print(f"  DOI->PMID esearch failed for {doi}: {e}")
        time.sleep(0.15)
    return mapping


# ============================================================
# MAIN
# ============================================================
def main(backfill: bool = True, backfill_only: bool = False):
    """Score new PubMed records and fetch their full text.

    backfill      — after the normal run, retry the articles earlier runs left
                    at fulltext_source='none'. On by default: an article stuck
                    at 'none' is stuck for good otherwise, and the retry is
                    cheap (one batched idconv call, then a fetch only for the
                    articles that have since become available).
    backfill_only — do only that retry: no PubMed search, no scoring."""
    print(f"Output folder: {OUTPUT_DIR}")
    print(f"High-confidence CSV: {HIGH_CONF_CSV}")

    if backfill_only:
        run_backfill()
        return

    print(f"Confidence threshold: score >= {MIN_CONFIDENCE_SCORE}")
    started = datetime.utcnow().isoformat()

    # The full query runs every time; seen_pmids.txt is what makes a run
    # incremental. Restricting retrieval to records indexed since the last run
    # ([EDAT] window) used to do that job, but it filters at PubMed's end,
    # before the seen set is consulted: a record indexed before the last run
    # could never be reconsidered, so a recalibrated scoring table, an edited
    # query or a lost state file would silently leave those records behind
    # forever. Re-running the whole query costs two esearch calls, and articles
    # already in seen_pmids.txt are dropped below without a metadata fetch.
    since = load_last_run()
    print(f"Last run: {since}" if since else "First run")
    query = QUERY

    exclude_dois = load_exclude_dois()
    exclude_pmids = set()
    if exclude_dois:
        print(f"Loaded {len(exclude_dois)} DOIs to exclude; resolving to PMIDs...")
        exclude_pmids = dois_to_pmids(exclude_dois)
        print(f"  {len(exclude_pmids)} of those map to PMIDs in PubMed")

    # Manual allowlist: force-analyze these DOIs regardless of score / year
    # window / seen / exclude. Resolved with the esearch fallback so paywalled
    # (not-in-PMC) papers still get a PMID and enter the run.
    include_dois = load_include_dois()
    include_pmids: set[str] = set()
    if include_dois:
        # Only the ones not already in the CSV. The allowlist exists to get a
        # paper past the year window and the seen set the first time it is
        # named; re-analyzing it on every later run just appends another row
        # for an article already present and costs a DOI lookup per paper.
        # Delete an article's rows from the CSV to have it analyzed again.
        in_csv = load_existing_csv_dois()
        pending = [d for d in include_dois if d not in in_csv]
        print(f"Loaded {len(include_dois)} DOIs to force-include; "
              f"{len(include_dois) - len(pending)} already in the CSV")
        if pending:
            print(f"  resolving {len(pending)} new one(s)...")
            include_map = resolve_dois_to_pmids(pending)
            include_pmids = set(include_map.values())
            unresolved = [d for d in pending if d not in include_map]
            print(f"  {len(include_pmids)} resolved to PMIDs"
                  + (f"; {len(unresolved)} could not be resolved" if unresolved else ""))
            for d in unresolved:
                print(f"    unresolved DOI: {d}")

    pmids = search_pmids(query)
    seen = load_seen_pmids() | load_existing_csv_pmids()
    skip = seen | exclude_pmids
    todo = [p for p in pmids if p not in skip]
    # Force-include manually requested DOIs even when they fall outside the
    # search's year window, were already seen, or sit on the exclude list.
    todo_set = set(todo)
    forced = [p for p in include_pmids if p not in todo_set]
    if forced:
        todo = todo + forced
    print(f"{len(seen)} previously processed, {len(exclude_pmids)} in exclude list, "
          f"{len(forced)} force-included, {len(todo)} to fetch")

    new_articles = fetch_metadata(todo) if todo else []

    if not new_articles:
        save_last_run(started)
        print("\nNo new articles.")
        if backfill:
            run_backfill()
        print("Run complete.")
        return

    print()
    print_score_summary(new_articles)

    high, low = filter_high_confidence(new_articles)
    # Manually-included articles bypass the confidence threshold (the user
    # explicitly asked to analyze them), but keep their real score visible and
    # tag them so they're distinguishable from auto-discovered rows in the CSV.
    if include_pmids:
        promoted = [a for a in low if a["pmid"] in include_pmids]
        if promoted:
            high = high + promoted
            low = [a for a in low if a["pmid"] not in include_pmids]
        for a in high:
            if a["pmid"] in include_pmids:
                a["signals"] = (a.get("signals", "").strip()
                                + " | FORCED (manual include)").lstrip(" |")
        if promoted:
            print(f"  {len(promoted)} manually-included article(s) promoted "
                  f"past the score threshold")
    print(f"\n{len(high)} articles meet threshold (score >= {MIN_CONFIDENCE_SCORE}); "
          f"{len(low)} dropped.")

    # Write high-confidence rows to CSV BEFORE attempting PDFs.
    # If the script crashes during PDF download, the CSV stays consistent.
    append_to_csv(high)

    downloaded, csv_updates = fetch_fulltext(high)
    update_csv_pdf_paths(csv_updates)

    # Mark every PMID we processed as seen (high AND low) so we don't re-fetch
    append_seen_pmids(a["pmid"] for a in new_articles)
    save_last_run(started)

    backfilled = run_backfill() if backfill else 0

    total_in_csv = len(load_existing_csv_pmids())
    print("\n" + "=" * 50)
    print("Run complete.")
    print(f"  New articles processed:        {len(new_articles)}")
    print(f"  New high-confidence (in CSV):  {len(high)}")
    print(f"  Low-confidence (dropped):      {len(low)}")
    print(f"  Full-text XML obtained:        {downloaded}")
    if backfill:
        print(f"  Recovered by backfill:         {backfilled}")
    print(f"  (PMC, then Europe PMC, then Elsevier for 10.1016 DOIs with a key)")
    print(f"  Total high-confidence in CSV:  {total_in_csv}")
    print(f"  Output CSV:                    {HIGH_CONF_CSV}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="Score new PubMed records for dose-response model evidence "
                    "and fetch their full text.")
    group = ap.add_mutually_exclusive_group()
    group.add_argument(
        "--no-backfill", action="store_true",
        help="skip the retry of articles left at fulltext_source=none "
             "(the retry runs by default)")
    group.add_argument(
        "--backfill-only", action="store_true",
        help="only retry those articles: no PubMed search, no scoring")
    args = ap.parse_args()
    main(backfill=not args.no_backfill, backfill_only=args.backfill_only)