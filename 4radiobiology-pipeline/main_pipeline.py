#!/usr/bin/env python3
"""
Main Pipeline Orchestrator (v10 — XML + PDF ingestion, resolved bibliography)

Coordinates full-text ingestion and LLM data extraction for radiotherapy
articles.

Ingestion (articles/):
  • Open-access papers arrive as clean JATS full-text XML
    (articles/PMID_<pmid>.xml) plus figure images (articles/PMID_<pmid>_img/),
    fetched by the classification stage. The XML body prose and tables are read
    directly and the figures are OCR'd.
  • Paywalled papers are not in PMC and never will be — which is most of the
    manual database. Drop their PDFs into articles/ and they are ingested too
    (see article_data_processing/pdf_extraction). Use adopt_pdfs.py to give a
    publisher download its PMID_<pmid>.pdf name first. Where both an XML and a
    PDF exist for a PMID, the XML wins.

Bibliography:
  • First Author / Title / Journal / Year / DOI / URL are resolved from the
    article's PMID — JATS front matter, then article_classification.csv, then
    PubMed — never taken from the model, which stamped a single author onto 45
    of 50 articles and fabricated DOIs. Override with --keep-llm-bibliography.

Run from project root: python main_pipeline.py
"""

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from article_data_processing.xml_extraction.xml_extraction import build_article_text

# Upstream fetch/filter step. Run before extraction so articles/ is freshly
# populated with JATS XML. Guarded because it pulls in Bio.Entrez/requests,
# which may not be installed in extraction-only environments.
try:
    from article_classification.article_classification import main as run_classification
except ImportError:
    run_classification = None

from article_data_processing.data_extraction.data_extraction import (
    extract_two_pass,
    flatten,
    run_qa,
    CSV_COLUMNS,
    BACKEND,
    MODEL,
    VLLM_URL,
    OLLAMA_URL,
)

# Evaluation runners (STEP 2 only — the STEP-1 PDF-conversion eval is retired
# along with the PDF path). Both run on every results file the pipeline writes:
# the reference-based one scores the rows the manual DB already has, the
# reference-free one covers every row including articles nobody curated yet.
DEFAULT_MANUAL_DB = (Path(__file__).resolve().parent / "article_data_processing" /
                     "data_extraction" / "evaluation" / "DB.xlsx")

try:
    from article_data_processing.data_extraction.evaluation.run_pipeline_evaluation import run_pipeline_evaluation
except ImportError:
    run_pipeline_evaluation = None

try:
    from article_data_processing.data_extraction.evaluation.final_eval import (
        run_reference_free_evaluation,
    )
except ImportError:
    run_reference_free_evaluation = None

# Bibliography comes from the PMID, not from the LLM. Guarded so an environment
# without Bio.Entrez still runs (it then falls back to the XML front matter and
# the classification CSV).
# Every run also writes its results in the manual DB's own sheet layout, so the
# file can go straight into the platform's import (scripts/bddDistance.py reads
# DB.xlsx strictly by column position — a differently shaped file silently lands
# every value in the wrong column). Guarded: without openpyxl the CSV still runs.
try:
    from article_data_processing.results_to_db_format import convert as to_db_format
except ImportError:
    to_db_format = None

try:
    from article_data_processing.bibliography import (
        resolve as resolve_bibliography,
        apply_to_rows as apply_bibliography,
        save_cache as save_bibliography_cache,
    )
except ImportError:
    resolve_bibliography = apply_bibliography = save_bibliography_cache = None


# ─────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────
def _is_retryable(exc: Exception) -> bool:
    """Transient context-overflow or JSON parse errors are worth a retry."""
    if isinstance(exc, json.JSONDecodeError):
        return True
    msg = str(exc).lower()
    return (
        "400 bad request" in msg
        or "context length" in msg
        or "maximum context" in msg
        or "input_tokens" in msg
        or "too long" in msg
    )


def _img_dir_for(xml_path: Path) -> Path | None:
    """articles/PMID_<pmid>.xml → articles/PMID_<pmid>_img/ (if it exists)."""
    guess = xml_path.with_name(f"{xml_path.stem}_img")
    return guess if guess.is_dir() else None


def _discover_articles(articles_dir: Path) -> list[Path]:
    """All processable articles in articles/, XML and PDF alike.

    Open-access papers arrive as PMID_<pmid>.xml from the classification step.
    Paywalled papers — the majority of the manual database — are not in PMC and
    have to be supplied by hand as PDFs; any *.pdf in the folder is picked up.

    When the same PMID has both an XML and a PDF the XML wins: it is structured,
    so its tables and sections are exact rather than reconstructed from glyph
    positions. PDFs whose name carries no PMID are still processed; their
    provenance is the filename (see adopt_pdfs.py, which renames them once
    their DOI has been resolved to a PMID)."""
    xmls = sorted(articles_dir.glob("PMID_*.xml"))
    have = {m.group(1) for p in xmls
            if (m := re.search(r"PMID[_-]?(\d+)", p.name))}

    pdfs, unnamed = [], []
    for p in sorted(articles_dir.glob("*.pdf")):
        m = re.search(r"PMID[_-]?(\d+)", p.name)
        if m and m.group(1) in have:
            print(f"ⓘ {p.name}: XML already present for PMID {m.group(1)} — "
                  f"using the XML, skipping the PDF.")
            continue
        if not m:
            unnamed.append(p.name)
        pdfs.append(p)

    if unnamed:
        # Without a PMID we cannot tell whether an XML already covers this
        # paper, so it may be extracted twice, and its bibliography cannot be
        # resolved. adopt_pdfs.py identifies and renames these.
        print(f"⚠ {len(unnamed)} PDF(s) carry no PMID in the filename: "
              f"{', '.join(unnamed[:5])}{' …' if len(unnamed) > 5 else ''}\n"
              f"  Run 'python article_classification/adopt_pdfs.py --apply' "
              f"first — otherwise they get no bibliography and may duplicate an "
              f"article already covered by XML.", file=sys.stderr)

    if pdfs:
        print(f"ⓘ {len(pdfs)} PDF article(s) alongside {len(xmls)} XML article(s).")
    return xmls + pdfs


# ─────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="RT Extractor v10 — XML + PDF ingestion",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Every JATS XML and PDF in the 'articles/' folder is processed automatically.
An XML article's text comes from its full-text XML (body + tables) plus OCR of
its figure images; a PDF's comes from its extracted text and captioned tables.
Backend/model are hardcoded in the data_extraction module.
        """,
    )
    parser.add_argument("--output", default="", help="Output CSV filename")
    parser.add_argument("--json-out", default="", help="Output JSON filename")
    parser.add_argument(
        "--reference", default="", help="Reference CSV for QA (e.g. Book1.csv)"
    )
    parser.add_argument("--no-qa", action="store_true", help="Skip QA report")
    parser.add_argument(
        "--no-db-format", action="store_true",
        help="Skip the DB-layout .xlsx written next to the results CSV",
    )
    parser.add_argument(
        "--skip-classification", action="store_true",
        help="Skip the upstream PubMed classification/fetch step and process "
             "whatever JATS XML is already in articles/.",
    )
    parser.add_argument("--no-ocr", action="store_true",
                        help="Skip figure-image OCR (use XML body + tables only)")
    parser.add_argument(
        "--keep-llm-bibliography", action="store_true",
        help="Keep the model's First Author / Title / Journal / Year / DOI / URL "
             "instead of resolving them from the PMID. For debugging only — the "
             "model's values for these fields are unreliable.",
    )
    parser.add_argument(
        "--max-chars", type=int, default=50000,
        help="Max characters per article (default 50000). Pipeline auto-retries "
             "with smaller budgets on context overflow / JSON parse failures.",
    )
    parser.add_argument(
        "--manual-db",
        default=str(DEFAULT_MANUAL_DB),
        help="Path to manual reference database (DB.xlsx) for data extraction "
             "evaluation. Defaults to the bundled copy, so the evaluation runs "
             "on every run; pass an empty string to skip it.",
    )
    args = parser.parse_args()

    # Hardcoded runtime config
    args.backend = BACKEND
    args.model = MODEL
    args.vllm_url = VLLM_URL
    args.ollama_url = OLLAMA_URL

    # ── Step 0: classify + fetch new articles from PubMed ──────────
    # Populates articles/ with fresh JATS XML before extraction. A failure
    # here is non-fatal: we fall back to whatever XML is already on disk.
    if args.skip_classification:
        print("ⓘ Classification step skipped (--skip-classification).")
    elif run_classification is None:
        print("⚠ Classification module unavailable (missing Bio.Entrez/requests) "
              "— processing existing articles/ only.", file=sys.stderr)
    else:
        print(f"\n{'═'*70}")
        print(f"  STEP 0 — PubMed classification + full-text fetch")
        print(f"{'═'*70}")
        try:
            run_classification()
        except Exception as e:
            print(f"⚠ Classification step failed: {e}\n"
                  f"  Continuing with existing articles/ contents.",
                  file=sys.stderr)

    # ── Discover inputs ────────────────────────────────────────────
    articles_dir = Path(__file__).parent / "articles"
    if not articles_dir.is_dir():
        print(f"Error: folder '{articles_dir}' not found.", file=sys.stderr)
        sys.exit(1)

    xml_paths = _discover_articles(articles_dir)
    if not xml_paths:
        print(f"Error: no full-text XML or PDF found in '{articles_dir}/'. "
              f"Run the classification step first to fetch articles, or drop "
              f"non-open-access PDFs into that folder.", file=sys.stderr)
        sys.exit(1)

    # ── Output paths ───────────────────────────────────────────────
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    results_dir = Path(__file__).parent / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    if args.output:
        output_path = Path(args.output)
        if not output_path.is_absolute():
            output_path = results_dir / output_path
    else:
        output_path = results_dir / f"results_{ts}.csv"

    # Step-1 artifact: the exact text the LLM saw, written per article.
    converted_dir = results_dir / "converted_text"
    converted_dir.mkdir(parents=True, exist_ok=True)

    # ── Banner ─────────────────────────────────────────────────────
    print(f"\n{'═'*70}")
    print(f"  RT Extractor v10 — XML + PDF ingestion")
    print(f"{'═'*70}")
    print(f"  Backend            : {args.backend.upper()}")
    print(f"  Model              : {args.model}")
    n_pdf = sum(1 for p in xml_paths if p.suffix.lower() == ".pdf")
    print(f"  Articles           : {len(xml_paths)} "
          f"({len(xml_paths) - n_pdf} XML, {n_pdf} PDF)")
    print(f"  Figure OCR         : {'DISABLED' if args.no_ocr else 'enabled'}")
    print(f"  Output CSV         : {output_path}")
    if args.reference:
        print(f"  Reference          : {args.reference}")
    if args.manual_db:
        print(f"  Manual DB (eval)   : {args.manual_db}")
    print(f"{'═'*70}\n")

    all_results = []
    all_raw = []
    extraction_log = []   # one row per article
    hf_cache = {}

    # ── Per-article processing ────────────────────────────────────
    for i, xml_path in enumerate(xml_paths, 1):
        print(f"[{i}/{len(xml_paths)}] {xml_path.name}")
        t0 = time.time()

        img_dir = None if args.no_ocr else _img_dir_for(xml_path)
        n_images = sum(1 for _ in img_dir.iterdir()) if img_dir else 0

        # Auto-retry budgets: full → half → quarter, only on transient
        # context-overflow (HTTP 400) or JSON parse errors.
        budgets = [args.max_chars]
        for divisor in (2, 4):
            shrunk = args.max_chars // divisor
            if shrunk >= 8000 and shrunk not in budgets:
                budgets.append(shrunk)

        extracted = None
        last_err: Exception | None = None

        for attempt, mc in enumerate(budgets, 1):
            if attempt > 1:
                print(f"  ↻ Retry {attempt-1}/{len(budgets)-1} with --max-chars {mc}")
            try:
                # ─── Step 1: XML (+ figure OCR) → text ───────────────
                text, tables_str = build_article_text(xml_path, img_dir, max_chars=mc)
                ocr_note = f"  +OCR({n_images} fig)" if img_dir else ""
                print(f"  ✓ XML read: {len(text)} chars, "
                      f"{len(tables_str)} table chars{ocr_note}")

                # Persist Step-1 artifact for evaluation / inspection.
                txt_out_path = converted_dir / f"{xml_path.stem}.txt"
                try:
                    payload = text if not tables_str else f"{text}\n\n{tables_str}"
                    txt_out_path.write_text(payload, encoding="utf-8")
                except Exception as e:
                    print(f"  ⚠ Could not save converted txt: {e}", file=sys.stderr)

                # ─── Step 2: text → structured data via LLM ──────────
                extracted = extract_two_pass(
                    text,
                    args.backend, args.model, args.vllm_url, args.ollama_url,
                    hf_cache, tables_str=tables_str,
                )
                break  # success — exit retry loop

            except Exception as e:
                last_err = e
                if _is_retryable(e) and attempt < len(budgets):
                    print(f"  ⚠ {type(e).__name__}: {str(e)[:120]} — will retry "
                          f"with smaller budget", file=sys.stderr)
                    continue
                break  # non-retryable, or out of budgets

        # ─── Build log entry for this article ──────────────────────
        log_entry = {
            "article":   xml_path.name,
            "n_images":  n_images,
            "n_rows":    0,
            "error":     "",
            "elapsed_s": round(time.time() - t0, 1),
        }

        if extracted is None:
            err_msg = (f"JSON parse failed after all retries: {last_err}"
                       if isinstance(last_err, json.JSONDecodeError)
                       else f"Error after all retries: {last_err}")
            print(f"  ✗ {err_msg}", file=sys.stderr)
            log_entry["error"] = str(last_err)[:200] if last_err else ""
            extraction_log.append(log_entry)
            print()
            continue

        # ─── Step 3: flatten to CSV rows ───────────────────────────
        rows = flatten(xml_path.name, extracted)

        # ─── Step 3b: authoritative bibliography ───────────────────
        # First Author / Title / Journal / Year / DOI / URL never come from the
        # model: it stamped one author onto 45 of 50 articles and invented DOIs
        # in the 2026-08-20 run. Every article here is keyed by PMID, so these
        # fields are looked up instead. See article_data_processing.bibliography.
        if resolve_bibliography and not args.keep_llm_bibliography:
            try:
                bib = resolve_bibliography(xml_path)
                if bib:
                    n_fixed = apply_bibliography(rows, bib)
                    print(f"  ✓ bibliography: {bib.get('first_author', '?')} "
                          f"{bib.get('year', '')} — {n_fixed} field(s) corrected")
                else:
                    print(f"  ⚠ no bibliography resolved for {xml_path.name} — "
                          f"leaving the model's values", file=sys.stderr)
            except Exception as e:
                print(f"  ⚠ bibliography lookup failed: {type(e).__name__}: {e}",
                      file=sys.stderr)

        all_results.extend(rows)
        all_raw.append({"file": xml_path.name, "data": extracted})
        log_entry["n_rows"] = len(rows)
        log_entry["elapsed_s"] = round(time.time() - t0, 1)
        extraction_log.append(log_entry)
        print(f"  ✓ {len(rows)} row(s) in {log_entry['elapsed_s']}s")
        print()

    # ═══════════════════════════════════════════════════════════════
    # STEP 2 — text → structured data  (output + evaluation)
    # ═══════════════════════════════════════════════════════════════
    # Always write the CSV — even on 0 rows (header only). A 0-row run that
    # writes NO file used to let the reference-free evaluator silently fall back
    # to the newest *older* results_*.csv (it picks by mtime), so the job tail
    # reported a healthy score for a stale run while today's run extracted
    # nothing. Writing a header-only file makes this run's result unambiguous
    # and keeps the "latest CSV" the evaluator sees pointing at this run.
    # encoding="utf-8-sig" writes a UTF-8 BOM so Excel (which otherwise decodes
    # .csv with the legacy Windows-1252 codepage on double-click) detects UTF-8
    # and renders ≥, –, º, χ, ü, etc. correctly instead of mojibake (â‰¥, â€“…).
    if save_bibliography_cache:
        save_bibliography_cache()

    with open(output_path, "w", newline="", encoding="utf-8-sig", errors="replace") as f:
        writer = csv.DictWriter(
            f, fieldnames=CSV_COLUMNS, extrasaction="ignore"
        )
        writer.writeheader()
        writer.writerows(all_results)
    if all_results:
        print(f"✓ Results CSV       → {output_path}  ({len(all_results)} rows)")
    else:
        print(f"⚠ No results extracted — wrote header-only CSV → {output_path}")

    # ── results in the manual DB's layout, ready to import ───────────
    # Same rows as the CSV, remapped onto DB.xlsx's 163-column DataToBeImported
    # sheet (blank spacers kept, bare '95%CI lower limit' headers restored under
    # their parameter, QC-formula block left empty, PMID in the unused column A).
    # The file is cumulative: the rows already in --manual-db (the last imported
    # state) are carried into it before this run's rows are appended, because the
    # platform importer rebuilds the whole DB from the single file it is given.
    if all_results and not args.no_db_format and to_db_format:
        # same resolution as the evaluation step below; None falls back to the
        # bundled DB.xlsx, which is also the layout template
        base_db = Path(args.manual_db) if args.manual_db else None
        if base_db is not None and not base_db.is_absolute():
            base_db = Path(__file__).parent / base_db
        try:
            db_fmt = to_db_format(output_path, verbose=False,
                                  base=base_db if base_db and base_db.exists()
                                  else None)
        except Exception as e:
            print(f"  ⚠ DB-format export failed: {type(e).__name__}: {e}",
                  file=sys.stderr)
        else:
            if db_fmt:
                print(f"✓ Results (DB layout) → {db_fmt['out']}  "
                      f"({db_fmt['total']} rows = {db_fmt['carried']} already in "
                      f"{db_fmt['base'] or 'the DB'} + {db_fmt['rows']} new)")
                if db_fmt["skipped"]:
                    print(f"  {db_fmt['skipped']} extracted row(s) were already "
                          f"in the database — see the Issues sheet")
                if db_fmt.get("fixed"):
                    print(f"  {db_fmt['fixed']} value(s) corrected automatically "
                          f"(mm→cm, units split out of the value) — every "
                          f"change is listed in the Issues sheet")
                if db_fmt["errors"]:
                    print(f"  ⚠ {db_fmt['errors']} blocking issue(s) before this "
                          f"can be imported ({', '.join(db_fmt['blocking'])}) "
                          f"— see the Issues sheet")

    # ── STEP 2 evaluations ────────────────────────────────────────
    # Both run on the CSV this run just wrote, every time it is written, and
    # both report next to it under results/evaluation/ carrying the same
    # timestamp — so a report can always be traced back to the CSV it scored.
    # `output_path`, not "newest results_*.csv": picking by mtime is what let a
    # run be scored against an older CSV and report those numbers as if new.
    eval_dir = results_dir / "evaluation"

    # accuracy vs the manually curated DB — only covers rows a curator has done
    if all_results and args.manual_db and run_pipeline_evaluation:
        manual_db_path = Path(args.manual_db)
        if not manual_db_path.is_absolute():
            manual_db_path = Path(__file__).parent / manual_db_path

        if manual_db_path.exists():
            print(f"\n  ▶ Evaluating STEP 2 (data extraction vs manual DB) — "
                  f"CSV: {output_path.name}")
            try:
                run_pipeline_evaluation(
                    manual_xlsx=manual_db_path,
                    pipeline_csv=output_path,
                    output_xlsx=eval_dir / f"data_extraction_evaluation_{ts}.xlsx",
                )
            except Exception as e:
                print(f"⚠ Data extraction evaluation failed: {e}", file=sys.stderr)
        else:
            print(f"⚠ Manual reference database not found: {manual_db_path}",
                  file=sys.stderr)
    elif not all_results:
        print("ⓘ Data-extraction evaluation skipped (no rows extracted).")
    elif not args.manual_db:
        print("ⓘ Data-extraction evaluation skipped (--manual-db set to empty).")
    elif not run_pipeline_evaluation:
        print("ⓘ Data-extraction evaluation module not available — skipped.")

    # reference-free: needs no ground truth, so it covers EVERY article
    if all_results and run_reference_free_evaluation:
        print(f"\n  ▶ Evaluating STEP 2 (reference-free) — CSV: "
              f"{output_path.name}")
        try:
            run_reference_free_evaluation(
                pipeline_csv=output_path,
                output_xlsx=eval_dir / f"reference_free_evaluation_{ts}.xlsx",
                converted_text_dir=results_dir / "converted_text",
                pdf_dir=articles_dir,
            )
        except Exception as e:
            print(f"⚠ Reference-free evaluation failed: {e}", file=sys.stderr)
    elif not all_results:
        print("ⓘ Reference-free evaluation skipped (no rows extracted).")
    elif not run_reference_free_evaluation:
        print("ⓘ Reference-free evaluation module not available — skipped.")

    # ── Summary ───────────────────────────────────────────────────
    n_total  = len(extraction_log)
    n_ok     = sum(1 for e in extraction_log if not e["error"])
    n_errors = n_total - n_ok
    n_rows   = sum(e["n_rows"] for e in extraction_log)

    print(f"\n{'─'*70}")
    print(f"  Ingestion Summary")
    print(f"{'─'*70}")
    print(f"  Articles          : {n_total}")
    print(f"  Extracted OK      : {n_ok}  ({n_rows} row(s))")
    if n_errors:
        print(f"  Hard errors       : {n_errors}")
        for e in extraction_log:
            if e["error"]:
                print(f"      • {e['article']:<40s}  {e['error'][:80]}")

    # ── JSON dump (optional) ──────────────────────────────────────
    if args.json_out and all_raw:
        json_out_path = Path(args.json_out)
        if not json_out_path.is_absolute():
            json_out_path = results_dir / json_out_path
        json_out_path.write_text(
            json.dumps(all_raw, indent=2, ensure_ascii=False)
        )
        print(f"✓ JSON              → {json_out_path}")

    # ── QA report (optional) ──────────────────────────────────────
    if all_results and not args.no_qa:
        run_qa(all_results, reference_path=args.reference)

    print(f"\nDone. {len(all_results)} row(s) → {output_path}\n")


if __name__ == "__main__":
    main()
