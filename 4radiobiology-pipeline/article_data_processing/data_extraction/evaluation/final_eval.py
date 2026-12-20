"""
Reference-free evaluation for the data-extraction step.

WHY THIS EXISTS
───────────────
`evaluate_pipeline.py` only scores pipeline rows whose DOI is present in the
manually-curated reference DB (DB.xlsx). Any *new* article — i.e. anything not
yet in the manual DB — is silently skipped, so the bulk of a real run gets no
quality signal at all.

This module fills that gap. It scores EVERY extracted row without needing
ground truth, using two families of checks:

  1. GROUNDEDNESS (faithfulness) — does each extracted value actually appear in
     the source article text?  The converted text lives in
     <repo>/results/converted_text/<Article>.txt
     (keyed by the CSV 'Article' column, with the .pdf extension swapped for
     .txt). A value that cannot be found in its source is a likely
     hallucination. This is the single most important signal for new articles.

  2. STRUCTURAL VALIDITY — internal-consistency checks that need no source:
       • model → parameter rules (LKB has no s/γ; Seriality has no m/n; …)
       • numeric plausibility (D50 ∈ (0, 120] Gy, probabilities in [0,1], …)
       • confidence-interval ordering (lower ≤ point estimate ≤ upper)
       • controlled-vocabulary conformance (Model, RT technique, Structure)
       • required-field coverage per row (a model row needs at least D50, etc.)

These two scores are complementary: groundedness catches "the value is wrong /
invented", validity catches "the value is internally impossible". Neither
requires the manual DB, so this runs on the 5/8 articles the existing evaluator
cannot touch — and on the other 3 too, as an independent cross-check.

OUTPUT
──────
An .xlsx workbook with sheets:
  • Summary               — headline scores (overall, grounded %, valid %)
  • Per-Article           — scores broken down per source article
  • Per-Column            — groundedness broken down per field
  • Groundedness Detail   — every non-empty cell, whether it was found in source
  • Validity Issues       — every structural-rule violation, with the rule named

USAGE
─────
  # As a script (takes a results CSV; auto-picks the latest one if omitted):
  python final_eval.py [results_YYYYmmdd_HHMMSS.csv]

  # As a callable (mirrors run_pipeline_evaluation's signature so main_pipeline
  # can call both evaluations the same way; this one needs no manual DB):
  from article_data_processing.data_extraction.evaluation.final_eval import (
      run_reference_free_evaluation)
  run_reference_free_evaluation(pipeline_csv=..., converted_text_dir=..., output_xlsx=...)
"""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# ═══════════════════════════════════════════════════════════════
# PATHS
# ═══════════════════════════════════════════════════════════════
EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = (EVAL_DIR / ".." / ".." / ".." / "results").resolve()
CONVERTED_TEXT_DIR = RESULTS_DIR / "converted_text"
# Original PDFs live at <repo>/articles/<Article>. Grounding against the PDF
# (not just the converted .txt) separates extraction errors from conversion
# errors: a value missing from the .txt but present in the PDF means the
# PDF→text step dropped it, not that the extractor invented it.
PDF_DIR = (EVAL_DIR / ".." / ".." / ".." / "articles").resolve()


def _latest_results_csv(results_dir: Path) -> Path:
    csvs = sorted(
        results_dir.glob("results_*.csv"),
        key=lambda f: f.stat().st_mtime,
        reverse=True,
    )
    if not csvs:
        raise FileNotFoundError(f"No results_*.csv files found in {results_dir}")
    return csvs[0]


# ═══════════════════════════════════════════════════════════════
# WHICH COLUMNS GET WHICH TREATMENT
# ═══════════════════════════════════════════════════════════════
# Columns we never try to ground (bookkeeping, derived, or boilerplate).
# Boolean/judgment columns ('Yes'/'No') are *inferred*, not quoted verbatim,
# so grounding them produces false 'ungrounded' flags — exclude them.
SKIP_GROUNDING = {
    "Article", "DOI", "URL", "Guideline Link",
    "α/β for correction of fractionation /Gy",  # pipeline defaults this to "3"
    "Comments", "Other comments",
    "Concomitant Chemotherapy", "Other treatments",
    "Objective assessment", "Subjective Assessment",
    "Tissue inhomogeneities corrections",
}

# Numeric parameter columns subject to plausibility / CI checks.
PARAM_COLS = {"D50", "s", "γ", "m", "n", "k"}

# Probability-like columns expected in [0, 1].
PROB_COLS = {"p", "AUC"}

# Free-text / descriptive columns: ground by token overlap, not exact substring,
# because the pipeline paraphrases these.
TEXT_COLS = {
    "Endpoint description", "Clinical history", "Model Description",
    "Structure segmentation description", "Fitting method",
    "Objective assessment", "Subjective Assessment", "Fields description",
    "Histologic finding", "Title", "Journal reference",
}

# Controlled vocabularies — the canonical forms the extractor normalises to.
# (Kept loose: membership is checked case-insensitively, substrings allowed.)
MODEL_VOCAB = {"lkb", "lyman", "seriality", "relative seriality",
               "critical volume", "logistic", "poisson", "probit"}
RT_VOCAB = {"3dcrt", "imrt", "vmat", "tomotherapy", "sbrt", "impt",
            "protons", "wbrt", "arc", "crt", "rt"}

PLACEHOLDERS = {
    "", "nan", "nr", "n/a", "na", "none", "not specified",
    "not reported", "unknown", "-", "--",
}

# Columns the extractor canonicalises away from the paper's wording. Grounding
# a canonical token ('lkb') against source text fails because the paper says
# 'Lyman' or 'Lyman-Kutcher-Burman'. For these, finding ANY known alias in the
# source counts as grounded. Aliases mirror the *_NAME_MAP tables in
# data_extraction.py — keep them loosely in sync.
CANONICAL_ALIASES = {
    "Model": {
        "lkb": ["lkb", "lyman", "kutcher", "burman"],
        "seriality": ["seriality", "relative seriality"],
        "relative seriality": ["seriality"],
        "critical volume": ["critical volume", "critical-volume"],
        "logistic": ["logistic"],
        "poisson": ["poisson"],
    },
    "RT technique": {
        "3dcrt": ["3dcrt", "3d-crt", "3d crt", "3-d", "conformal"],
        "imrt": ["imrt", "intensity-modulated", "intensity modulated"],
        "vmat": ["vmat", "volumetric"],
        "tomotherapy": ["tomotherapy", "helical"],
        "impt": ["impt", "proton"],
        "wbrt": ["wbrt", "whole brain", "whole-brain"],
    },
}


# ═══════════════════════════════════════════════════════════════
# TEXT NORMALISATION FOR GROUNDING
# ═══════════════════════════════════════════════════════════════
def _strip_accents(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)
    )


def normalize_for_search(s: str) -> str:
    """Lower-case, strip accents, collapse whitespace & punctuation noise.

    Applied identically to the source text and to each extracted value so that
    'IMRT/3D-CRT' is findable inside 'imrt 3d crt' etc.
    """
    s = _strip_accents(str(s)).lower()
    s = s.replace("–", "-").replace("—", "-")
    s = re.sub(r"[^\w.%/<>=-]+", " ", s)  # keep digits, %, comparison/range chars
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"\w+", normalize_for_search(s)))


def is_placeholder(val) -> bool:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return True
    return str(val).strip().lower() in PLACEHOLDERS


def _numeric_tokens(s: str) -> list[str]:
    """Pull standalone numbers out of a value (e.g. '35.0 Gy' -> ['35']).

    pandas stores integer columns as floats ('15' -> '15.0'), but the source
    text says '15'. So whole-valued floats are emitted without the '.0' to
    keep the source search honest.
    """
    out = []
    for tok in re.findall(r"\d+(?:\.\d+)?", str(s)):
        if tok.endswith(".0"):
            out.append(tok[:-2])
        else:
            out.append(tok)
    return out


# ═══════════════════════════════════════════════════════════════
# GROUNDEDNESS
# ═══════════════════════════════════════════════════════════════
def _load_source_text(article: str) -> str | None:
    """Resolve an Article cell ('foo.pdf') to its converted text, normalised."""
    if not article:
        return None
    stem = Path(str(article)).stem
    candidate = CONVERTED_TEXT_DIR / f"{stem}.txt"
    if not candidate.exists():
        return None
    raw = candidate.read_text(encoding="utf-8", errors="ignore")
    return normalize_for_search(raw)


def _load_pdf_text(article: str) -> str | None:
    """Extract text directly from the original PDF, normalised.

    Uses pdfplumber (the same library the conversion step uses) so the
    comparison is apples-to-apples. Returns None if the PDF is missing or
    pdfplumber is unavailable, in which case PDF grounding is reported as
    'no_source' rather than failing the run.
    """
    if not article:
        return None
    name = Path(str(article)).name
    pdf_path = PDF_DIR / name
    if not pdf_path.exists():
        # Article cell might lack the extension; try adding .pdf.
        pdf_path = PDF_DIR / f"{Path(str(article)).stem}.pdf"
    if not pdf_path.exists():
        return None
    try:
        import pdfplumber
    except ImportError:
        print("⚠ pdfplumber not installed — PDF grounding disabled "
              "(pip install pdfplumber)", file=sys.stderr)
        return None
    try:
        parts = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                parts.append(page.extract_text() or "")
                # Include table cell text too, so values that live only in
                # tables are findable.
                try:
                    for table in page.extract_tables() or []:
                        for row in table:
                            parts.append(
                                " ".join(str(c or "") for c in row)
                            )
                except Exception:
                    pass
        return normalize_for_search("\n".join(parts))
    except Exception as e:
        print(f"⚠ Could not read PDF {pdf_path.name}: {e}", file=sys.stderr)
        return None


def ground_value(value, source_norm: str, column: str) -> tuple[str, str]:
    """Decide whether `value` is supported by `source_norm`.

    Returns (status, detail) where status is one of:
      'grounded'      — found in source
      'ungrounded'    — not found (likely hallucination)
      'skipped'       — empty / placeholder / non-grounding column
      'no_source'     — source text unavailable for this article
    """
    if column in SKIP_GROUNDING:
        return "skipped", "column not grounded"
    if is_placeholder(value):
        return "skipped", "empty"
    if source_norm is None:
        return "no_source", "no converted text for article"

    v = normalize_for_search(value)
    if not v:
        return "skipped", "empty after normalisation"

    # 0. Canonicalised categorical columns: the paper uses different wording
    #    than the extractor's canonical token, so look for any known alias.
    if column in CANONICAL_ALIASES:
        aliases = CANONICAL_ALIASES[column].get(v)
        if aliases:
            for alias in aliases:
                if normalize_for_search(alias) in source_norm:
                    return "grounded", f"alias '{alias}' present in source"
            return "ungrounded", "no known alias found in source"
        # Unknown canonical value — fall through to generic checks.

    # 1. Direct substring — the strongest signal.
    if v in source_norm:
        return "grounded", "verbatim substring"

    # 2. Numeric columns: the exact number must appear in the source.
    if column in PARAM_COLS | PROB_COLS or re.fullmatch(r"[\d.,;\s/<>=%-]+", v):
        nums = _numeric_tokens(value)
        if nums and all(
            re.search(rf"(?<!\d){re.escape(n)}(?!\d)", source_norm) for n in nums
        ):
            return "grounded", f"numeric value(s) present: {', '.join(nums)}"
        if nums:
            missing = [n for n in nums
                       if not re.search(rf"(?<!\d){re.escape(n)}(?!\d)", source_norm)]
            return "ungrounded", f"number(s) not in source: {', '.join(missing)}"

    # 3. Free-text / descriptive columns: token-overlap threshold.
    if column in TEXT_COLS:
        toks = _tokens(value)
        if toks:
            present = sum(1 for t in toks if t in source_norm)
            ratio = present / len(toks)
            if ratio >= 0.6:
                return "grounded", f"token overlap {ratio:.0%}"
            return "ungrounded", f"token overlap only {ratio:.0%}"

    # 4. Short categorical values: require every token to appear.
    toks = [t for t in _tokens(value) if len(t) > 1]
    if toks and all(t in source_norm for t in toks):
        return "grounded", "all tokens present"

    return "ungrounded", "value not located in source text"


# ═══════════════════════════════════════════════════════════════
# STRUCTURAL VALIDITY
# ═══════════════════════════════════════════════════════════════
def _to_float(val):
    if is_placeholder(val):
        return None
    try:
        return float(str(val).split()[0].replace(",", "."))
    except (ValueError, IndexError):
        return None


def validate_row(row: dict) -> list[dict]:
    """Return a list of rule violations for a single extracted row.

    Each violation: {'rule': ..., 'column': ..., 'detail': ..., 'severity': ...}
    severity ∈ {'error', 'warning'}.
    """
    issues: list[dict] = []
    model = str(row.get("Model", "")).lower()

    def add(rule, column, detail, severity="error"):
        issues.append({"rule": rule, "column": column,
                       "detail": detail, "severity": severity})

    # ── Rule A: model → parameter applicability ──────────────────
    if "lkb" in model or "lyman" in model:
        if not is_placeholder(row.get("s")):
            add("model_param_applicability", "s",
                f"s={row.get('s')!r} must be empty for LKB/Lyman")
        if not is_placeholder(row.get("γ")):
            add("model_param_applicability", "γ",
                f"γ={row.get('γ')!r} must be empty for LKB/Lyman")
    if "seriality" in model:
        for col in ("m", "n"):
            if not is_placeholder(row.get(col)):
                add("model_param_applicability", col,
                    f"{col}={row.get(col)!r} must be empty for Seriality")
    if "critical" in model:
        for col in ("m", "n", "s"):
            if not is_placeholder(row.get(col)):
                add("model_param_applicability", col,
                    f"{col}={row.get(col)!r} must be empty for Critical Volume")

    # ── Rule B: numeric plausibility ─────────────────────────────
    d50 = _to_float(row.get("D50"))
    if d50 is not None and not (0 < d50 <= 120):
        add("numeric_plausibility", "D50",
            f"D50={d50} outside plausible (0, 120] Gy")
    elif not is_placeholder(row.get("D50")) and d50 is None:
        add("numeric_plausibility", "D50",
            f"D50={row.get('D50')!r} is non-numeric", severity="warning")

    for col in PROB_COLS:
        v = _to_float(row.get(col))
        if v is not None and not (0 <= v <= 1):
            add("numeric_plausibility", col,
                f"{col}={v} outside [0, 1]")

    for col in ("m", "n", "s", "γ", "k"):
        v = _to_float(row.get(col))
        if v is not None and v < 0:
            add("numeric_plausibility", col, f"{col}={v} is negative")

    # ── Rule C: confidence-interval ordering ─────────────────────
    # Columns look like 'D50 95%CI lower limit' / 'D50 95%CI upper limit'.
    for param in ("D50", "s", "γ", "m", "n", "k"):
        point = _to_float(row.get(param))
        for level in ("95", "68"):
            lo = _to_float(row.get(f"{param} {level}%CI lower limit"))
            hi = _to_float(row.get(f"{param} {level}%CI upper limit"))
            if lo is not None and hi is not None and lo > hi:
                add("ci_ordering", f"{param} {level}%CI",
                    f"lower {lo} > upper {hi}")
            if point is not None:
                if lo is not None and point < lo:
                    add("ci_ordering", f"{param} {level}%CI",
                        f"point {point} < lower {lo}", severity="warning")
                if hi is not None and point > hi:
                    add("ci_ordering", f"{param} {level}%CI",
                        f"point {point} > upper {hi}", severity="warning")

    # ── Rule D: controlled vocabulary ────────────────────────────
    if model and model not in PLACEHOLDERS:
        if not any(tok in model for tok in MODEL_VOCAB):
            add("controlled_vocab", "Model",
                f"Model={row.get('Model')!r} not in known vocabulary",
                severity="warning")
    rt = str(row.get("RT technique", "")).lower()
    if rt and rt not in PLACEHOLDERS:
        if not any(tok in rt for tok in RT_VOCAB):
            add("controlled_vocab", "RT technique",
                f"RT technique={row.get('RT technique')!r} not in known vocabulary",
                severity="warning")

    # ── Rule E: required-field coverage ──────────────────────────
    # A genuine NTCP model row should carry at least a model name and D50.
    if is_placeholder(row.get("Model")):
        add("required_field", "Model", "model row has no Model name")
    if is_placeholder(row.get("D50")):
        add("required_field", "D50", "model row has no D50",
            severity="warning")
    if is_placeholder(row.get("Structure")):
        add("required_field", "Structure", "row has no Structure",
            severity="warning")
    if is_placeholder(row.get("Endpoint")):
        add("required_field", "Endpoint", "row has no Endpoint",
            severity="warning")

    return issues


# ═══════════════════════════════════════════════════════════════
# MAIN EVALUATION
# ═══════════════════════════════════════════════════════════════
def classify_combined(txt_status: str, pdf_status: str) -> tuple[str, str]:
    """Combine the .txt and PDF grounding verdicts into one signal.

    Returns (combined_status, diagnosis). combined_status is one of:
      'grounded'          value found in the PDF (the source of truth)
      'ungrounded'        value found in neither PDF nor converted text
      'conversion_loss'   in PDF but NOT in converted text — PDF→text dropped it
      'conversion_added'  in converted text but NOT in PDF — conversion artifact
      'skipped' / 'no_source' as before
    The diagnosis string explains which way the two sources disagreed.
    """
    # If either side couldn't be evaluated, defer to the one that could.
    if txt_status == "skipped" or pdf_status == "skipped":
        return "skipped", ""
    if txt_status == "no_source" and pdf_status == "no_source":
        return "no_source", "neither converted text nor PDF available"

    pdf_known = pdf_status in ("grounded", "ungrounded")
    txt_known = txt_status in ("grounded", "ungrounded")

    # PDF is the authoritative source when we have it.
    if pdf_known:
        if pdf_status == "grounded" and txt_status == "grounded":
            return "grounded", "present in both PDF and converted text"
        if pdf_status == "grounded" and txt_status == "ungrounded":
            return "conversion_loss", \
                "in PDF but missing from converted text — conversion dropped it"
        if pdf_status == "ungrounded" and txt_status == "grounded":
            return "conversion_added", \
                "in converted text but not in PDF — conversion artifact or paraphrase"
        # ungrounded in both
        return "ungrounded", "not found in PDF or converted text"

    # No PDF available — fall back to txt verdict only.
    if txt_known:
        return txt_status, "(PDF unavailable; judged on converted text only)"
    return "no_source", ""


def evaluate(pipeline: pd.DataFrame, converted_text_dir: Path,
             pdf_dir: Path | None = None):
    """Run grounding (vs converted text AND PDF) + validity over every row."""
    global CONVERTED_TEXT_DIR, PDF_DIR
    CONVERTED_TEXT_DIR = converted_text_dir
    if pdf_dir is not None:
        PDF_DIR = pdf_dir

    grounding_records: list[dict] = []
    validity_records: list[dict] = []

    # Cache source text per article (both sources).
    txt_cache: dict[str, str | None] = {}
    pdf_cache: dict[str, str | None] = {}

    cols = [c for c in pipeline.columns if c not in ("_doi",)]

    STATUSES = ("grounded", "ungrounded", "conversion_loss",
                "conversion_added", "skipped", "no_source")

    per_article = {}     # article -> counters
    per_column = {c: {s: 0 for s in STATUSES} for c in cols}

    for idx, prow in pipeline.iterrows():
        article = str(prow.get("Article", "")) or f"row{idx}"
        if article not in txt_cache:
            txt_cache[article] = _load_source_text(article)
            pdf_cache[article] = _load_pdf_text(article)
        txt_norm = txt_cache[article]
        pdf_norm = pdf_cache[article]

        pa = per_article.setdefault(article, {
            "rows": 0, **{s: 0 for s in STATUSES},
            "errors": 0, "warnings": 0,
            "has_txt": txt_norm is not None,
            "has_pdf": pdf_norm is not None,
        })
        pa["rows"] += 1

        # Groundedness, cell by cell, against BOTH sources.
        for col in cols:
            if col == "Article":
                continue
            val = prow.get(col)
            txt_status, txt_detail = ground_value(val, txt_norm, col)
            pdf_status, pdf_detail = ground_value(val, pdf_norm, col)
            combined, diagnosis = classify_combined(txt_status, pdf_status)

            per_column[col][combined] += 1
            pa[combined] += 1
            if combined in ("grounded", "ungrounded",
                            "conversion_loss", "conversion_added"):
                grounding_records.append({
                    "Article": article, "Row": idx, "Column": col,
                    "Value": "" if is_placeholder(val) else str(val),
                    "In PDF": {"grounded": "yes", "ungrounded": "no"}.get(
                        pdf_status, "n/a"),
                    "In Converted Text": {"grounded": "yes",
                                          "ungrounded": "no"}.get(
                        txt_status, "n/a"),
                    "Status": combined, "Detail": diagnosis,
                })

        # Structural validity, whole row.
        issues = validate_row(prow.to_dict())
        for iss in issues:
            if iss["severity"] == "error":
                pa["errors"] += 1
            else:
                pa["warnings"] += 1
            validity_records.append({
                "Article": article, "Row": idx,
                "Rule": iss["rule"], "Column": iss["column"],
                "Severity": iss["severity"], "Detail": iss["detail"],
            })

    # ── Aggregate scores ──────────────────────────────────────────
    g_total = sum(r["Status"] == "grounded" for r in grounding_records)
    u_total = sum(r["Status"] == "ungrounded" for r in grounding_records)
    loss_total = sum(r["Status"] == "conversion_loss" for r in grounding_records)
    added_total = sum(r["Status"] == "conversion_added" for r in grounding_records)
    # Faithfulness denominator: grounded + ungrounded + conversion_added all had
    # the chance to be verified against the PDF; conversion_loss is a conversion
    # fault, not an extraction fault, so it's reported separately.
    pdf_denom = g_total + u_total + added_total
    grounded_pct = g_total / max(pdf_denom, 1) * 100

    total_rows = len(pipeline)
    rows_with_error = len({
        (r["Article"], r["Row"]) for r in validity_records
        if r["Severity"] == "error"
    })
    valid_pct = (total_rows - rows_with_error) / max(total_rows, 1) * 100

    n_errors = sum(r["Severity"] == "error" for r in validity_records)
    n_warnings = sum(r["Severity"] == "warning" for r in validity_records)

    return {
        "grounding_records": grounding_records,
        "validity_records": validity_records,
        "per_article": per_article,
        "per_column": per_column,
        "grounded_total": g_total,
        "ungrounded_total": u_total,
        "conversion_loss_total": loss_total,
        "conversion_added_total": added_total,
        "grounded_pct": grounded_pct,
        "total_rows": total_rows,
        "rows_with_error": rows_with_error,
        "valid_pct": valid_pct,
        "n_errors": n_errors,
        "n_warnings": n_warnings,
        "columns": cols,
        "articles_without_source": [
            a for a, pa in per_article.items()
            if not pa["has_txt"] and not pa["has_pdf"]
        ],
        "articles_without_pdf": [
            a for a, pa in per_article.items() if not pa["has_pdf"]
        ],
    }


# ═══════════════════════════════════════════════════════════════
# XLSX REPORT
# ═══════════════════════════════════════════════════════════════
HDR_FONT = Font(name="Arial", bold=True, size=11, color="FFFFFF")
HDR_FILL = PatternFill("solid", fgColor="2F5496")
NORM_FONT = Font(name="Arial", size=10)
GREEN = PatternFill("solid", fgColor="C6EFCE")
RED = PatternFill("solid", fgColor="FFC7CE")
YELLOW = PatternFill("solid", fgColor="FFEB9C")
ORANGE = PatternFill("solid", fgColor="FCE4D6")  # conversion loss/added
GRAY = PatternFill("solid", fgColor="E0E0E0")
BORDER = Border(left=Side("thin"), right=Side("thin"),
                top=Side("thin"), bottom=Side("thin"))


def _write_header(ws, headers, row=1):
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font = HDR_FONT
        c.fill = HDR_FILL
        c.alignment = Alignment(horizontal="center", wrap_text=True)
        c.border = BORDER


def _write_row(ws, values, row, fills=None):
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.font = NORM_FONT
        c.border = BORDER
        if fills and i - 1 < len(fills) and fills[i - 1]:
            c.fill = fills[i - 1]


def _auto_width(ws, headers, min_w=12, max_w=55):
    for i in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(i)].width = min(
            max(min_w, len(str(headers[i - 1])) + 4), max_w
        )


def _acc_fill(pct):
    return GREEN if pct >= 80 else (YELLOW if pct >= 50 else RED)


def build_report(res: dict, pipeline_csv: Path, output_xlsx: Path):
    wb = Workbook()

    # ─── Sheet 1: Summary ───
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = "REFERENCE-FREE DATA-EXTRACTION EVALUATION"
    ws["A1"].font = Font(name="Arial", bold=True, size=14, color="2F5496")
    ws["A2"] = f"Source results: {pipeline_csv.name}"
    ws["A2"].font = Font(name="Arial", size=10, color="666666")

    r = 4
    rows = [
        ("Rows evaluated", res["total_rows"], None),
        ("Articles evaluated", len(res["per_article"]), None),
        ("", "", None),
        ("GROUNDEDNESS — value verified against the original PDF", "", "section"),
        ("  Grounded (in PDF + converted text)", res["grounded_total"], GREEN),
        ("  Ungrounded (in NEITHER — likely hallucination)",
         res["ungrounded_total"],
         RED if res["ungrounded_total"] else GREEN),
        ("  Groundedness score", f'{res["grounded_pct"]:.1f}%',
         _acc_fill(res["grounded_pct"])),
        ("", "", None),
        ("CONVERSION DIAGNOSIS (PDF vs converted text)", "", "section"),
        ("  Conversion loss (in PDF, missing from text)",
         res["conversion_loss_total"],
         ORANGE if res["conversion_loss_total"] else GREEN),
        ("  Conversion added (in text, not in PDF)",
         res["conversion_added_total"],
         ORANGE if res["conversion_added_total"] else GREEN),
        ("", "", None),
        ("STRUCTURAL VALIDITY (internal consistency)", "", "section"),
        ("  Rows with ≥1 error", res["rows_with_error"],
         RED if res["rows_with_error"] else GREEN),
        ("  Validity score (error-free rows)", f'{res["valid_pct"]:.1f}%',
         _acc_fill(res["valid_pct"])),
        ("  Total errors", res["n_errors"],
         RED if res["n_errors"] else GREEN),
        ("  Total warnings", res["n_warnings"],
         YELLOW if res["n_warnings"] else GREEN),
    ]
    for label, val, fill in rows:
        if fill == "section":
            ws.cell(row=r, column=1, value=label).font = Font(
                name="Arial", bold=True, size=11)
        else:
            ws.cell(row=r, column=1, value=label).font = NORM_FONT
            c = ws.cell(row=r, column=2, value=val)
            c.font = NORM_FONT
            c.border = BORDER
            if fill:
                c.fill = fill
        r += 1

    if res["articles_without_pdf"]:
        r += 1
        ws.cell(row=r, column=1,
                value="⚠ Articles with NO PDF found (judged on converted text only):"
                ).font = Font(name="Arial", bold=True, size=10, color="C00000")
        r += 1
        for a in res["articles_without_pdf"]:
            ws.cell(row=r, column=1, value=f"   {a}").font = NORM_FONT
            r += 1

    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 16

    # ─── Sheet 2: Per-Article ───
    ws_a = wb.create_sheet("Per-Article")
    headers = ["Article", "Rows", "PDF?", "Text?", "Grounded", "Ungrounded",
               "Conv. loss", "Conv. added", "Grounded %", "Errors", "Warnings"]
    _write_header(ws_a, headers)
    rr = 2
    for article, pa in sorted(res["per_article"].items()):
        denom = pa["grounded"] + pa["ungrounded"] + pa["conversion_added"]
        gpct = pa["grounded"] / max(denom, 1) * 100
        vals = [article, pa["rows"],
                "yes" if pa["has_pdf"] else "NO",
                "yes" if pa["has_txt"] else "NO",
                pa["grounded"], pa["ungrounded"],
                pa["conversion_loss"], pa["conversion_added"],
                f"{gpct:.1f}%" if denom else "n/a",
                pa["errors"], pa["warnings"]]
        fills = [None, None,
                 GREEN if pa["has_pdf"] else RED,
                 GREEN if pa["has_txt"] else RED,
                 None,
                 RED if pa["ungrounded"] else None,
                 ORANGE if pa["conversion_loss"] else None,
                 ORANGE if pa["conversion_added"] else None,
                 _acc_fill(gpct) if denom else GRAY,
                 RED if pa["errors"] else None,
                 YELLOW if pa["warnings"] else None]
        _write_row(ws_a, vals, rr, fills)
        rr += 1
    _auto_width(ws_a, headers)
    ws_a.freeze_panes = "A2"

    # ─── Sheet 3: Per-Column groundedness ───
    ws_c = wb.create_sheet("Per-Column")
    headers = ["Column", "Grounded", "Ungrounded", "Conv. loss", "Conv. added",
               "Skipped/empty", "No source", "Grounded %"]
    _write_header(ws_c, headers)
    rr = 2
    for col in res["columns"]:
        if col == "Article":
            continue
        cs = res["per_column"][col]
        denom = cs["grounded"] + cs["ungrounded"] + cs["conversion_added"]
        gpct = cs["grounded"] / max(denom, 1) * 100
        vals = [col, cs["grounded"], cs["ungrounded"],
                cs["conversion_loss"], cs["conversion_added"],
                cs["skipped"], cs["no_source"],
                f"{gpct:.1f}%" if denom else "n/a"]
        fills = [None, None, RED if cs["ungrounded"] else None,
                 ORANGE if cs["conversion_loss"] else None,
                 ORANGE if cs["conversion_added"] else None,
                 None, None, _acc_fill(gpct) if denom else GRAY]
        _write_row(ws_c, vals, rr, fills)
        rr += 1
    _auto_width(ws_c, headers)
    ws_c.freeze_panes = "A2"

    # ─── Sheet 4: Groundedness Detail ───
    ws_g = wb.create_sheet("Groundedness Detail")
    headers = ["Article", "Row", "Column", "Value", "In PDF",
               "In Converted Text", "Status", "Detail"]
    _write_header(ws_g, headers)
    rr = 2
    # Worst first: ungrounded, then conversion problems, then grounded.
    _order = {"ungrounded": 0, "conversion_loss": 1,
              "conversion_added": 2, "grounded": 3}
    ordered = sorted(res["grounding_records"],
                     key=lambda x: (_order.get(x["Status"], 9), x["Article"]))
    status_fill = {"grounded": GREEN, "ungrounded": RED,
                   "conversion_loss": ORANGE, "conversion_added": ORANGE}
    for rec in ordered:
        vals = [rec["Article"], rec["Row"], rec["Column"], rec["Value"],
                rec["In PDF"], rec["In Converted Text"],
                rec["Status"], rec["Detail"]]
        fill = status_fill.get(rec["Status"], GRAY)
        _write_row(ws_g, vals, rr, [fill] * len(vals))
        rr += 1
    _auto_width(ws_g, headers)
    ws_g.freeze_panes = "A2"

    # ─── Sheet 5: Validity Issues ───
    ws_v = wb.create_sheet("Validity Issues")
    headers = ["Article", "Row", "Rule", "Column", "Severity", "Detail"]
    _write_header(ws_v, headers)
    rr = 2
    for rec in sorted(res["validity_records"],
                      key=lambda x: (x["Severity"] != "error", x["Article"])):
        vals = [rec["Article"], rec["Row"], rec["Rule"], rec["Column"],
                rec["Severity"], rec["Detail"]]
        fill = RED if rec["Severity"] == "error" else YELLOW
        _write_row(ws_v, vals, rr, [fill] * len(vals))
        rr += 1
    _auto_width(ws_v, headers)
    ws_v.freeze_panes = "A2"

    output_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_xlsx))


# ═══════════════════════════════════════════════════════════════
# CALLABLE ENTRY POINT (mirrors run_pipeline_evaluation)
# ═══════════════════════════════════════════════════════════════
def run_reference_free_evaluation(
    pipeline_csv: Path | str,
    output_xlsx: Path | str,
    converted_text_dir: Path | str | None = None,
    pdf_dir: Path | str | None = None,
):
    pipeline_csv = Path(pipeline_csv)
    output_xlsx = Path(output_xlsx)
    converted_text_dir = (
        Path(converted_text_dir) if converted_text_dir else CONVERTED_TEXT_DIR
    )
    pdf_dir = Path(pdf_dir) if pdf_dir else PDF_DIR

    pipeline = pd.read_csv(pipeline_csv)
    res = evaluate(pipeline, converted_text_dir, pdf_dir)
    build_report(res, pipeline_csv, output_xlsx)

    print(f"\n{'=' * 60}")
    print("REFERENCE-FREE EVALUATION")
    print(f"{'=' * 60}")
    print(f"Rows evaluated:      {res['total_rows']}")
    print(f"Articles:            {len(res['per_article'])}")
    print(f"Groundedness (PDF):  {res['grounded_pct']:.1f}%  "
          f"({res['grounded_total']} grounded / {res['ungrounded_total']} ungrounded)")
    print(f"Conversion loss:     {res['conversion_loss_total']}  "
          f"(in PDF but dropped from converted text)")
    print(f"Conversion added:    {res['conversion_added_total']}  "
          f"(in converted text but not in PDF)")
    print(f"Validity:            {res['valid_pct']:.1f}%  "
          f"({res['rows_with_error']} rows with errors)")
    print(f"Errors / warnings:   {res['n_errors']} / {res['n_warnings']}")
    if res["articles_without_pdf"]:
        print(f"⚠ No PDF for:        {', '.join(res['articles_without_pdf'])}")
    print(f"Report:              {output_xlsx}")
    print(f"{'=' * 60}")
    return res


# ═══════════════════════════════════════════════════════════════
# SCRIPT MODE
# ═══════════════════════════════════════════════════════════════
if __name__ == "__main__":
    from datetime import datetime

    # Prefer an explicit CSV path (run_pipeline.sh passes the exact file this run
    # produced). Falling back to "newest by mtime" is what let a 0-row run get
    # scored against a stale older CSV; the mtime line below makes any such stale
    # pick obvious in the log instead of silently reporting old numbers as new.
    if len(sys.argv) > 1:
        csv_path = Path(sys.argv[1]).resolve()
        if not csv_path.exists():
            print(f"ERROR: results CSV not found: {csv_path}", file=sys.stderr)
            sys.exit(1)
    else:
        csv_path = _latest_results_csv(RESULTS_DIR)

    mtime = datetime.fromtimestamp(csv_path.stat().st_mtime)
    out = RESULTS_DIR / "evaluation" / "reference_free_evaluation.xlsx"
    print(f"Pipeline CSV : {csv_path.name}  (written {mtime:%Y-%m-%d %H:%M})")
    print(f"Source texts : {CONVERTED_TEXT_DIR}")
    print(f"PDF source   : {PDF_DIR}")
    print(f"Output       : {out}")
    run_reference_free_evaluation(csv_path, out, CONVERTED_TEXT_DIR, PDF_DIR)