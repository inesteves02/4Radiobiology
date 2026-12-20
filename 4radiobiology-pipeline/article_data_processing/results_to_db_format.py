#!/usr/bin/env python3
"""
results_to_db_format.py — reshape a pipeline results CSV into the manual
database's own sheet layout.

The pipeline writes a flat CSV whose 116 data columns come from
training-data/Column_Variables.xlsx. That file is the DB template with its
blank spacer columns and its QC-formula block removed, so every pipeline column
maps back onto exactly one DB column. This script performs that inverse
mapping and emits an .xlsx whose 'DataToBeImported' sheet has the *identical*
163-column layout as DB.xlsx — blank spacers included, bare '95%CI lower limit'
headers restored under their parameter — so extracted rows can be lined up
against (or pasted straight into) the manual database.

Column A of the DB template is unused; the source PMID is written there so each
row keeps its provenance without disturbing the layout.

The output is CUMULATIVE. The platform importer (bddDistance.py) does not add
rows: it TRUNCATEs every table and rebuilds the whole database from the one
workbook it is given. A file holding only the newest run would therefore replace
the database with that batch and drop everything curated before it. So the rows
already in the base workbook are copied out first, verbatim, and only then are
this run's rows appended — old + new, ready to import as-is. The base defaults
to the same DB.xlsx used for the layout (i.e. the last imported state); point
--base at the previous output to chain runs. --no-merge restores the old
new-rows-only behaviour.

Rows whose (paper, structure, endpoint, model, D50) already exist in the base
are not appended twice; each one is listed in the Issues sheet instead.

Two extra sheets are always written:
  Provenance  — one row per output row: origin, PMID, source article, CSV row.
  Issues      — every problem found, with the exact cell it belongs to.

Value fixing comes in two tiers, because "can this be repaired safely" and
"how bad is it if imported" are different questions:

  ALWAYS ON   the LOSSLESS fixes: mm -> cm, '6 MV' -> 6 + Unit=MV, '2 Gy' -> 2.
              Each only rewrites a value into the form its own DB column
              already declares, so no information is lost and there is nothing
              for a curator to arbitrate. Leaving them undone is what puts a
              10x slice thickness into the database.
  --normalize the LOSSY repairs: blanking a DOI that several articles claim
              (which drops the URL too, on the right row as well as the wrong
              ones) and collapsing duplicate rows. Both destroy data the
              curator may want to judge, so they stay opt-in.
  --raw       neither tier: a pure structural remap that changes no value.
              This is the view to use when measuring what the extraction
              itself produced, since the always-on tier would otherwise
              flatter it.

Every change of either tier is listed in the Issues sheet with its
before/after, and the detection it repaired is marked '<severity> (fixed)' and
dropped from the error count, so "N error(s)" means N things still need a human.

main_pipeline.py calls convert() at the end of every run, so each run
already leaves an import-ready <results>_db_format.xlsx next to its CSV
(disable with --no-db-format), with the lossless tier applied. Run it by hand
only to re-shape an older CSV, to add --normalize, or to inspect --raw.

Usage:
    python article_data_processing/results_to_db_format.py
    python article_data_processing/results_to_db_format.py --normalize
    python article_data_processing/results_to_db_format.py --raw
    python article_data_processing/results_to_db_format.py \
        --results results/results_20260821_011058.csv \
        --base results/results_20260814_090311_db_format.xlsx \
        --out results/final_db_format.xlsx
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "results"
DEFAULT_DB = (ROOT / "article_data_processing" / "data_extraction" /
              "evaluation" / "DB.xlsx")
DB_SHEET = "DataToBeImported"

# Header-canonicalisation vocabulary — must match data_extraction._canonical_headers
_PARAM_NAMES = {"D50", "s", "γ", "m", "n", "k"}
_CI_BARE = {"95%CI lower limit", "95%CI upper limit",
            "68%CI lower limit", "68%CI upper limit"}

# The QC-formula block at the right edge of DB.xlsx. These are the manual
# curator's own cross-checks, not extractable variables, so they stay empty.
QC_HEADERS = {"ci95 VS Ci68", "Test if CI are symmetric",
              "D50 95%L", "D50 95%U", "D50 68%L", "D50 68%U",
              "s 68%L", "s 68%U"}


# ══════════════════════════════════════════════════════════════════════════
# LAYOUT
# ══════════════════════════════════════════════════════════════════════════
def read_db_layout(db_path: Path):
    """Return (raw_header, canon_to_col) for the DB template.

    raw_header  : list of the sheet's first-row cells, in order, Nones kept.
    canon_to_col: {canonical pipeline column name -> 1-based DB column index}

    Canonicalisation reproduces data_extraction._canonical_headers exactly:
    a bare CI header is qualified with the parameter that precedes it, and any
    remaining duplicate gets a ' (n)' suffix. Blank cells are skipped for
    naming but their positions are preserved in raw_header.
    """
    wb = openpyxl.load_workbook(db_path, read_only=True, data_only=True)
    if DB_SHEET not in wb.sheetnames:
        # ValueError, not SystemExit: this runs inside main_pipeline.py, where a
        # bad template must not kill a run that has already produced its CSV.
        raise ValueError(f"'{DB_SHEET}' sheet not found in {db_path}")
    ws = wb[DB_SHEET]
    raw = list(next(ws.iter_rows(min_row=1, max_row=1, values_only=True)))
    wb.close()

    canon_to_col: dict[str, int] = {}
    seen: Counter = Counter()
    last_param = None
    for idx, cell in enumerate(raw, start=1):
        if cell is None or not str(cell).strip():
            continue
        name = str(cell).strip()
        if name in _PARAM_NAMES:
            last_param = name
        elif name in _CI_BARE and last_param:
            name = f"{last_param} {name}"
        seen[name] += 1
        if seen[name] > 1:
            name = f"{name} ({seen[name]})"
        canon_to_col[name] = idx
    return raw, canon_to_col


def read_db_rows(db_path: Path, n_cols: int):
    """Return the base workbook's data rows as (sheet_row, values) pairs.

    Values only — formulas come back as their cached result — which is what the
    duplicate check and the Provenance sheet need. The rows themselves are never
    rewritten from these values: the output is the base workbook with new rows
    appended to it, so the existing cells (formulas, formatting and all) are
    never touched. Fully empty rows are skipped, but the real sheet row is kept
    so appending lands in the right place even if the sheet has gaps.
    """
    wb = openpyxl.load_workbook(db_path, read_only=True, data_only=True)
    if DB_SHEET not in wb.sheetnames:
        wb.close()
        raise ValueError(f"'{DB_SHEET}' sheet not found in {db_path}")
    ws = wb[DB_SHEET]
    rows = []
    for n, values in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        row = list(values[:n_cols]) + [None] * max(0, n_cols - len(values))
        if any(v is not None and str(v).strip() for v in row):
            rows.append((n, row))
    wb.close()
    return rows


# ══════════════════════════════════════════════════════════════════════════
# IDENTITY
# ══════════════════════════════════════════════════════════════════════════
def _key(value) -> str:
    """Fold a cell to a comparable token: lowercase, single-spaced, 12.0 -> 12."""
    if value is None:
        return ""
    s = re.sub(r"\s+", " ", str(value)).strip().lower()
    f = _as_float(s)
    if f is not None:
        return f"{f:g}"
    return s


def row_signature(get) -> tuple:
    """Identity of one database row, from a get(column_name) accessor.

    A row is the same record as another when it describes the same fit of the
    same paper: same paper, structure, endpoint, model and D50. The paper is
    identified by its DOI when there is one, otherwise by first author + year,
    otherwise by PMID — the DB rows carry no PMID and the pipeline rows do not
    always resolve a DOI, so no single field identifies a paper on both sides.
    Returns () when even the paper cannot be identified, which never matches.
    """
    paper = (_key(get("DOI")) or
             f"{_key(get('First Author'))}|{_key(get('Year'))}".strip("|") or
             _key(get("PMID")))
    if not paper:
        return ()
    return (paper, _key(get("Structure")), _key(get("Endpoint")),
            _key(get("Model")), _key(get("D50")))


# ══════════════════════════════════════════════════════════════════════════
# NORMALISATION
# ══════════════════════════════════════════════════════════════════════════
_NUM = r"[-+]?\d+(?:[.,]\d+)?"
# Range separator as papers actually write it: hyphen, en dash, em dash or "to".
_RANGE_SEP = r"\s*(?:-|–|—|to)\s*"


def _as_float(txt: str):
    m = re.fullmatch(rf"\s*({_NUM})\s*", str(txt))
    return float(m.group(1).replace(",", ".")) if m else None


def fix_slice_thickness(val: str):
    """'3 mm' -> '0.3', '3-5 mm' -> '0.3-0.5' (the DB column is /cm).

    Ranges carry their unit once, at the end, and papers write the dash as a
    hyphen, an en dash or an em dash interchangeably. Converting the range is
    the same lossless mm->cm rescale as the single value, so it belongs with
    the automatic fixes rather than in the curator's queue.
    Returns (new, note) or None.
    """
    s = str(val)
    m = re.fullmatch(rf"\s*({_NUM})\s*mm\s*", s, re.I)
    if m:
        cm = float(m.group(1).replace(",", ".")) / 10.0
        return f"{cm:g}", f"'{val}' is mm; DB column is /cm -> {cm:g}"

    m = re.fullmatch(rf"\s*({_NUM}){_RANGE_SEP}({_NUM})\s*mm\s*", s, re.I)
    if m:
        lo = float(m.group(1).replace(",", ".")) / 10.0
        hi = float(m.group(2).replace(",", ".")) / 10.0
        rng = f"{lo:g}-{hi:g}"
        return rng, f"'{val}' is mm; DB column is /cm -> {rng}"

    return None


# Beam-energy unit, optionally per nucleon ('MeV/u' for ion beams).
_ENERGY_UNIT = r"(MV|MeV|GeV)(/[un])?"


def _energy_unit(base: str, per: str | None) -> str:
    return {"mv": "MV", "mev": "MeV", "gev": "GeV"}[base.lower()] + (
        per.lower() if per else "")


def _energy_part(part: str):
    """One '6 MV' / '8-18 MV' / '350 MeV/u' term -> (number_text, unit)."""
    m = re.fullmatch(rf"\s*({_NUM}){_RANGE_SEP}({_NUM})\s*{_ENERGY_UNIT}\s*",
                     part, re.I)
    if m:
        lo, hi = (g.replace(",", ".") for g in m.group(1, 2))
        return f"{lo}-{hi}", _energy_unit(m.group(3), m.group(4))

    m = re.fullmatch(rf"\s*({_NUM})\s*{_ENERGY_UNIT}\s*", part, re.I)
    if m:
        return m.group(1).replace(",", "."), _energy_unit(m.group(2), m.group(3))

    return None


def fix_energy(val: str):
    """'6 MV' -> ('6', 'MV'), '8-18 MV' -> ('8-18', 'MV'),
    '6 MV, 18 MV' -> ('6, 18', 'MV'), '350 MeV/u' -> ('350', 'MeV/u').

    The DB keeps the number in this column and the unit in 'Unit', so the only
    thing that moves is where the unit lives -- the quantity is untouched, which
    is what makes this safe to run unattended. A range or a list of beam
    energies is as valid a value as a single one: the importer routes any
    non-numeric cell to treatmentplan.energy_String (varchar 250), so nothing is
    lost by keeping the span. A list stays a comma list rather than becoming a
    dash range, because '6 MV, 18 MV' is two discrete beam energies, not a span.

    Terms carrying DIFFERENT units are left alone -- one 'Unit' cell cannot
    describe them, and picking one would silently relabel the other.
    Returns (new_energy, unit, note) or None.
    """
    # Split a list, but only on a comma followed by space: '6,5 MV' is one
    # European-decimal value, not two terms.
    parts = [p for p in re.split(r",\s+|\s+and\s+", str(val).strip()) if p.strip()]
    parsed = [_energy_part(p) for p in parts]
    if not parsed or any(q is None for q in parsed):
        return None

    units = {u for _, u in parsed}
    if len(units) != 1:
        return None

    unit = units.pop()
    num = ", ".join(n for n, _ in parsed)
    return num, unit, f"'{val}' -> Energy={num}, Unit={unit}"


# Treatment days in a normal week: radiotherapy is delivered Monday to Friday
# unless a paper says otherwise, so fractions/week = fractions/day x 5.
_TREATMENT_DAYS_PER_WEEK = 5


def _max_weekly_fractions(per_day: str) -> float:
    """The most fractions a week can physically hold, for THIS row.

    Treating every day of the week is the ceiling, so it scales with the row's
    own fractions/day: 7 for a daily schedule, 14 for a twice-daily one. A count
    at or under it is a plausible weekly rate and is left alone -- only a count
    above it has to be something else, namely the course total.
    """
    return (_as_float(per_day) or 1.0) * 7


def _num_span(val: str):
    """'1.8 Gy' -> (1.8, 1.8); '1.5-1.8 Gy' -> (1.5, 1.8). None if unparsable."""
    v = re.sub(r"\s*Gy(\s*\(RBE\))?\s*$", "", str(val).strip(), flags=re.I)
    m = re.fullmatch(rf"\s*({_NUM}){_RANGE_SEP}({_NUM})\s*", v)
    if m:
        lo, hi = (float(g.replace(",", ".")) for g in m.group(1, 2))
        return (lo, hi) if lo <= hi else (hi, lo)
    f = _as_float(v)
    return (f, f) if f is not None else None


def fix_weekly_fractions(val: str, per_day: str, total_dose: str,
                         dose_per_fraction: str):
    """A TOTAL fraction count sitting in the /wk column -> the weekly rate.

    Only a count that overshoots what a week can physically hold is treated as
    the course total; anything a week could actually deliver at this row's
    fractions/day is already a weekly rate and is returned untouched. The rate
    the column asks for then follows from that same fractions/day over a Mon-Fri
    week, and the row's dose figures corroborate the reading whenever both are
    present: total dose / dose-per-fraction lands on the same count.
    Returns (new, note) or None.
    """
    n = _as_float(val)
    if n is None or n <= _max_weekly_fractions(per_day):
        return None

    per_day_n = _as_float(per_day) or 1.0
    weekly = per_day_n * _TREATMENT_DAYS_PER_WEEK
    new = f"{weekly:g}"

    why = ""
    span, tot = _num_span(dose_per_fraction), _num_span(total_dose)
    if span and tot and span[0] > 0:
        lo, hi = tot[0] / span[1], tot[1] / span[0]
        if lo - 0.5 <= n <= hi + 0.5:
            why = (f", confirmed by {total_dose} / {dose_per_fraction} "
                   f"= {lo:g}-{hi:g} fractions" if lo != hi else
                   f", confirmed by {total_dose} / {dose_per_fraction} = {lo:g}")

    return new, (f"{n:g} is the TOTAL number of fractions{why}; the column is "
                 f"per week -> {new} ({per_day_n:g}/day x "
                 f"{_TREATMENT_DAYS_PER_WEEK} days)")


def strip_gy(val: str):
    """'2 Gy' -> '2'. Returns (new, note) or None. Leaves ranges/RBE alone."""
    m = re.fullmatch(rf"\s*({_NUM})\s*Gy\s*", str(val), re.I)
    if not m:
        return None
    num = m.group(1).replace(",", ".")
    return num, f"'{val}' -> {num} (column already carries the /Gy unit)"


# ══════════════════════════════════════════════════════════════════════════
# ISSUE DETECTION
# ══════════════════════════════════════════════════════════════════════════
def detect_issues(rows: list[dict], articles: list[str]) -> list[dict]:
    """Scan the results rows for the problems that block a clean DB import.

    Returns a list of {row, article, column, severity, issue, detail} dicts.
    'row' is the 1-based source-CSV data-row number.
    """
    issues: list[dict] = []

    def add(i, col, sev, kind, detail):
        issues.append({"row": i + 1, "article": articles[i], "column": col,
                       "severity": sev, "issue": kind, "detail": detail})

    # ── a DOI that appears under more than one article is provably wrong ──
    doi_articles = defaultdict(set)
    for i, r in enumerate(rows):
        d = (r.get("DOI") or "").strip().lower()
        if d:
            doi_articles[d].add(articles[i])
    for i, r in enumerate(rows):
        d = (r.get("DOI") or "").strip().lower()
        if d and len(doi_articles[d]) > 1:
            others = ", ".join(sorted(doi_articles[d]))
            add(i, "DOI", "error", "doi_collision",
                f"DOI '{d}' is assigned to {len(doi_articles[d])} different "
                f"articles ({others}) — at most one can be right")

    # ── duplicate / subset rows within one article ──
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        key = (articles[i], (r.get("Model") or "").strip().lower(),
               (r.get("D50") or "").strip())
        if key[1] or key[2]:
            groups[key].append(i)
    for key, idxs in groups.items():
        if len(idxs) < 2:
            continue
        filled = {i: sum(1 for v in rows[i].values() if str(v).strip()) for i in idxs}
        keep = max(idxs, key=lambda i: filled[i])
        for i in idxs:
            if i == keep:
                continue
            add(i, "", "error", "duplicate_row",
                f"same (article, Model={key[1]}, D50={key[2]}) as source row "
                f"{keep + 1}; this row has {filled[i]} filled fields vs "
                f"{filled[keep]} — candidate for removal")

    # ── unit / semantic mismatches ──
    for i, r in enumerate(rows):
        v = (r.get("planning slice thickness /cm") or "").strip()
        if v and re.search(r"\bmm\b", v, re.I):
            add(i, "planning slice thickness /cm", "error", "unit_mismatch",
                f"'{v}' is in mm but the DB column is /cm (10x error if imported)")

        v = (r.get("Energy /MV or MeV") or "").strip()
        if v and re.search(r"\b(MV|MeV)\b", v, re.I):
            add(i, "Energy /MV or MeV", "warning", "unit_in_value",
                f"'{v}' carries its unit; DB keeps the number here and the "
                f"unit in the separate 'Unit' column")

        # A count a week cannot hold at this row's fractions/day is the course
        # TOTAL in the wrong column. Same ceiling as fix_weekly_fractions, which
        # converts it to the rate this column asks for and so resolves this
        # detection -- the two must agree, or a converted row would be reported
        # as outstanding.
        v = (r.get("Nb fractions /wk") or "").strip()
        f = _as_float(v)
        ceiling = _max_weekly_fractions(r.get("nb fractions / day") or "")
        if f is not None and f > ceiling:
            add(i, "Nb fractions /wk", "warning", "high_fraction_count",
                f"{v} fractions/week exceeds the {ceiling:g} a week can hold at "
                f"{r.get('nb fractions / day') or 1} fraction(s)/day — this is "
                f"the TOTAL number of fractions; the column holds the rate")

        for col in ("Dose /fraction /Gy",
                    "Total prescription dose / Gy or DESCRIPTION OF PRESCRIPTION"):
            v = (r.get(col) or "").strip()
            if v and re.fullmatch(rf"\s*{_NUM}\s*Gy\s*", v, re.I):
                add(i, col, "warning", "unit_in_value",
                    f"'{v}' repeats the /Gy unit already in the column header")

        v = (r.get("FU duration") or "").strip()
        if v and re.search(r"\bGy\b", v, re.I):
            add(i, "FU duration", "error", "wrong_field",
                f"'{v}' is a dose, not a follow-up duration")

        # required identity fields. A missing Structure is fatal, not cosmetic:
        # the platform importer skips structure-less rows when filling the
        # `structure` table but still inserts one `studiedmodel` row per source
        # row, then links them positionally (idStructure = idStudiedModel). One
        # blank Structure therefore attaches every later model to the wrong
        # structure, and the tail rows point at structure ids that do not exist
        # -> foreign-key error part-way through an already-truncated database.
        if not (r.get("Structure") or "").strip():
            add(i, "Structure", "error", "missing_structure",
                "row has no Structure — the importer drops it from the "
                "`structure` table but keeps its model row, which shifts every "
                "later model onto the wrong structure and ends in a "
                "foreign-key error mid-import")
        for col in ("Endpoint", "Model"):
            if not (r.get(col) or "").strip():
                add(i, col, "warning", "missing_required",
                    f"row has no {col}")

    # ── columns the DB always fills that the pipeline never does ──
    for col, why in (("TYPE", "DB fills this for every row (OAR / target)"),
                     ("PAPER nb", "DB's paper foreign key — fills every row")):
        if not any((r.get(col) or "").strip() for r in rows):
            issues.append({"row": "", "article": "", "column": col,
                           "severity": "error", "issue": "column_never_filled",
                           "detail": f"empty in all {len(rows)} rows. {why}"})

    return issues


def apply_safe_fixes(rows: list[dict], articles: list[str],
                     src_rowno: list[int]) -> list[dict]:
    """Apply the LOSSLESS fixes in place. Returns a change log.

    Every fix here rewrites a value into the form its own DB column already
    declares, so there is nothing for a curator to arbitrate and these run on
    every export. The unit fixes preserve the quantity outright and only change
    how it is written. total_to_weekly is the one that rescales: the cell holds
    a course total where the column asks for a weekly rate, and the conversion
    assumes the Mon-Fri week that _TREATMENT_DAYS_PER_WEEK names. The original
    count stays visible in this log.
    """
    log: list[dict] = []

    def note(i, col, before, after, what, why=""):
        # before -> after says what changed; `why` carries the reasoning for the
        # one fix that rescales rather than re-expresses, so a curator can check
        # the conversion without reconstructing it from the row.
        detail = f"{before!r} -> {after!r}"
        log.append({"row": src_rowno[i], "article": articles[i], "column": col,
                    "severity": "fixed", "issue": what,
                    "detail": f"{detail}  ({why})" if why else detail})

    for i, r in enumerate(rows):
        v = (r.get("planning slice thickness /cm") or "").strip()
        if v:
            fix = fix_slice_thickness(v)
            if fix:
                r["planning slice thickness /cm"] = fix[0]
                note(i, "planning slice thickness /cm", v, fix[0], "mm_to_cm")

        v = (r.get("Energy /MV or MeV") or "").strip()
        if v:
            fix = fix_energy(v)
            if fix and not (r.get("Unit") or "").strip():
                r["Energy /MV or MeV"], r["Unit"] = fix[0], fix[1]
                note(i, "Energy /MV or MeV", v, f"{fix[0]} + Unit={fix[1]}",
                     "split_unit")

        # Before strip_gy touches them: the confirming arithmetic reads better
        # in the log with the units the paper wrote ("74 Gy / 2 Gy = 37").
        v = (r.get("Nb fractions /wk") or "").strip()
        if v:
            fix = fix_weekly_fractions(
                v, r.get("nb fractions / day") or "",
                r.get("Total prescription dose / Gy or DESCRIPTION OF PRESCRIPTION") or "",
                r.get("Dose /fraction /Gy") or "")
            if fix:
                r["Nb fractions /wk"] = fix[0]
                note(i, "Nb fractions /wk", v, fix[0], "total_to_weekly", fix[1])

        for col in ("Dose /fraction /Gy",
                    "Total prescription dose / Gy or DESCRIPTION OF PRESCRIPTION"):
            v = (r.get(col) or "").strip()
            if v:
                fix = strip_gy(v)
                if fix:
                    r[col] = fix[0]
                    note(i, col, v, fix[0], "strip_unit")

    return log


def apply_lossy_fixes(rows: list[dict], articles: list[str],
                      src_rowno: list[int]) -> list[dict]:
    """Apply the fixes that DESTROY data in place. Returns a change log.

    Blanking a colliding DOI clears the URL with it, and clears it on the one
    article the DOI really belongs to as well -- which of them that is cannot
    be decided from the extraction. Opt-in via --normalize.
    """
    log: list[dict] = []

    def note(i, col, before, after, what):
        log.append({"row": src_rowno[i], "article": articles[i], "column": col,
                    "severity": "fixed", "issue": what,
                    "detail": f"{before!r} -> {after!r}"})

    # blank DOIs that are provably wrong (one DOI, several articles)
    doi_articles = defaultdict(set)
    for i, r in enumerate(rows):
        d = (r.get("DOI") or "").strip().lower()
        if d:
            doi_articles[d].add(articles[i])
    for i, r in enumerate(rows):
        d = (r.get("DOI") or "").strip()
        if d and len(doi_articles[d.lower()]) > 1:
            r["DOI"] = ""
            r["URL"] = ""
            note(i, "DOI", d, "", "blanked_colliding_doi")

    return log


def drop_duplicates(rows: list[dict], articles: list[str],
                    src_rowno: list[int]):
    """Remove rows that duplicate a fuller row of the same (article, Model, D50).

    Returns (kept_rows, kept_articles, kept_src_rowno, dropped_log).
    """
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        key = (articles[i], (r.get("Model") or "").strip().lower(),
               (r.get("D50") or "").strip())
        if key[1] or key[2]:
            groups[key].append(i)

    drop: set[int] = set()
    log: list[dict] = []
    for key, idxs in groups.items():
        if len(idxs) < 2:
            continue
        filled = {i: sum(1 for v in rows[i].values() if str(v).strip()) for i in idxs}
        keep = max(idxs, key=lambda i: filled[i])
        for i in idxs:
            if i != keep:
                drop.add(i)
                log.append({"row": src_rowno[i], "article": articles[i],
                            "column": "", "severity": "fixed",
                            "issue": "dropped_duplicate",
                            "detail": f"duplicate of source row "
                                      f"{src_rowno[keep]} ({filled[i]} vs "
                                      f"{filled[keep]} filled fields)"})

    kept = [t for i, t in enumerate(zip(rows, articles, src_rowno))
            if i not in drop]
    return ([r for r, _, _ in kept], [a for _, a, _ in kept],
            [n for _, _, n in kept], log)


# ══════════════════════════════════════════════════════════════════════════
# RECONCILE DETECTION WITH REPAIR
# ══════════════════════════════════════════════════════════════════════════
# Which detected issue each fix makes moot. Without this the Issues sheet would
# keep reporting a repaired cell as an error, and the run summary would send the
# curator off to fix something the script had already fixed.
_RESOLVES = {
    "mm_to_cm": "unit_mismatch",
    "total_to_weekly": "high_fraction_count",
    "split_unit": "unit_in_value",
    "strip_unit": "unit_in_value",
    "blanked_colliding_doi": "doi_collision",
    "dropped_duplicate": "duplicate_row",
}


def mark_resolved(issues: list[dict], fixes: list[dict]) -> None:
    """Flag every detection that a fix repaired, in place.

    Both rows stay in the Issues sheet -- the detection says what was wrong and
    how bad it would have been, the fix says what it became -- but a resolved
    detection no longer counts towards the work the curator still has to do.
    """
    done = {(f["row"], f["column"], _RESOLVES[f["issue"]])
            for f in fixes if f["issue"] in _RESOLVES}
    for it in issues:
        if (it["row"], it["column"], it["issue"]) in done:
            it["resolved"] = True


# ══════════════════════════════════════════════════════════════════════════
# WRITE
# ══════════════════════════════════════════════════════════════════════════
def pmid_of(article: str) -> str:
    m = re.search(r"PMID[_-]?(\d+)", str(article), re.I)
    return m.group(1) if m else ""


def coerce(value: str):
    """Write numbers as numbers so the DB's own formulas can consume them."""
    s = str(value).strip()
    if not s:
        return None
    if re.fullmatch(rf"{_NUM}", s):
        f = float(s.replace(",", "."))
        return int(f) if f.is_integer() and abs(f) < 1e15 else f
    return s


def write_workbook(out_path: Path, raw_header, canon_to_col, rows, articles,
                   src_rowno, issues, source_csv, base_rows=(), base_name="",
                   base_path=None):
    hdr_font = Font(bold=True)
    hdr_fill = PatternFill("solid", fgColor="DDEBF7")

    if base_path is not None:
        # Start from the base workbook itself and append, rather than rebuilding
        # it from its values: the rows already in the database keep their exact
        # cells, including the QC formulas and the curator's formatting. Anything
        # rewritten from a cached value would come back a rounding step off.
        wb = openpyxl.load_workbook(base_path)
        ws = wb[DB_SHEET]
        for name in ("Provenance", "Issues", "README"):
            if name in wb.sheetnames:      # base was itself an output of this
                del wb[name]               # script — its sheets are stale now
        row_offset = max((n for n, _ in base_rows), default=1) + 1

        # Replace each formula by the value it last evaluated to. openpyxl writes
        # formulas without a cached result, and nothing in this chain recalculates
        # them: the importer reads the file through pandas, which would see an
        # empty cell where a CI limit used to be. The curator's own DB.xlsx is
        # never modified, so the live formulas are not lost, only this copy's.
        for n, values in base_rows:
            for idx in range(1, len(values) + 1):
                c = ws.cell(row=n, column=idx)
                if c.data_type == "f" or (isinstance(c.value, str)
                                          and c.value.startswith("=")):
                    c.value = values[idx - 1]
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = DB_SHEET
        for idx, cell in enumerate(raw_header, start=1):
            c = ws.cell(row=1, column=idx, value=cell)
            if cell is not None and str(cell).strip():
                c.font = hdr_font
                c.fill = hdr_fill
                c.alignment = Alignment(wrap_text=True, vertical="top")
        row_offset = 2

    if not str(ws.cell(row=1, column=1).value or "").strip():
        ws.cell(row=1, column=1, value="PMID").font = hdr_font
        ws.cell(row=1, column=1).fill = PatternFill("solid", fgColor="FCE4D6")

    unmapped = set()
    for n, (row, article) in enumerate(zip(rows, articles), start=row_offset):
        ws.cell(row=n, column=1, value=coerce(pmid_of(article)))
        for col_name, value in row.items():
            if col_name == "Article":
                continue
            dest = canon_to_col.get(col_name)
            if dest is None:
                if str(value).strip():
                    unmapped.add(col_name)
                continue
            v = coerce(value)
            if v is not None:
                ws.cell(row=n, column=dest, value=v)

    ws.freeze_panes = "B2"
    ws.column_dimensions["A"].width = 12
    if base_path is None:      # a base workbook keeps the widths it came with
        for idx, cell in enumerate(raw_header, start=1):
            if cell is not None and str(cell).strip():
                ws.column_dimensions[get_column_letter(idx)].width = min(
                    max(12, len(str(cell)) + 2), 40)

    # ── Provenance ──
    pv = wb.create_sheet("Provenance")
    pv.append(["Sheet row", "Origin", "PMID", "Article (source XML)",
               "Source CSV row", "Structure", "Endpoint", "Model", "D50"])
    for c in pv[1]:
        c.font = hdr_font

    def _cell(values, name):
        col = canon_to_col.get(name)
        v = values[col - 1] if col and col <= len(values) else None
        return "" if v is None else v

    for n, values in base_rows:
        pv.append([n, f"database ({base_name})" if base_name else "database",
                   values[0] if values and values[0] is not None else "", "", "",
                   _cell(values, "Structure"), _cell(values, "Endpoint"),
                   _cell(values, "Model"), _cell(values, "D50")])
    for n, (row, article, srow) in enumerate(zip(rows, articles, src_rowno),
                                             start=row_offset):
        pv.append([n, "this run", pmid_of(article), article, srow,
                   row.get("Structure", ""), row.get("Endpoint", ""),
                   row.get("Model", ""), row.get("D50", "")])
    for col, w in zip("ABCDEFGHI", (10, 22, 12, 26, 14, 22, 34, 16, 10)):
        pv.column_dimensions[col].width = w
    pv.freeze_panes = "A2"

    # ── Issues ──
    isw = wb.create_sheet("Issues")
    isw.append(["Source CSV row", "Article", "Column", "Severity", "Issue",
                "Detail"])
    for c in isw[1]:
        c.font = hdr_font
    sev_fill = {"error": PatternFill("solid", fgColor="FFC7CE"),
                "warning": PatternFill("solid", fgColor="FFEB9C"),
                "fixed": PatternFill("solid", fgColor="C6EFCE"),
                "resolved": PatternFill("solid", fgColor="E2EFDA"),
                "skipped": PatternFill("solid", fgColor="D9D9D9")}
    order = {"error": 0, "warning": 1, "fixed": 2, "skipped": 3}
    # a resolved detection sinks below everything still open, but stays above
    # the 'skipped' tail: it is history, not a to-do.
    for it in sorted(issues, key=lambda x: (order.get(x["severity"], 3)
                                            + (2.5 if x.get("resolved") else 0),
                                            x["issue"], str(x["row"]))):
        sev = it["severity"] + (" (fixed)" if it.get("resolved") else "")
        isw.append([it["row"], it["article"], it["column"], sev,
                    it["issue"], it["detail"]])
        f = (sev_fill["resolved"] if it.get("resolved")
             else sev_fill.get(it["severity"]))
        if f:
            isw.cell(row=isw.max_row, column=4).fill = f
    for col, w in zip("ABCDEF", (14, 22, 34, 10, 22, 90)):
        isw.column_dimensions[col].width = w
    isw.freeze_panes = "A2"

    # ── README ──
    rd = wb.create_sheet("README")
    for line in [
        ["Generated from", str(source_csv)],
        ["Layout template", "DB.xlsx / DataToBeImported"],
        ["Carried over from", base_name or "(nothing — new rows only)"],
        ["Sheet rows", len(base_rows) + len(rows)],
        ["  of which already in the database", len(base_rows)],
        ["  of which added by this run", len(rows)],
        [],
        ["This sheet is the WHOLE database, not just this run. The importer "
         "empties every table and rebuilds them from the workbook it is given, "
         "so importing a new-rows-only file would delete everything else."],
        [f"Rows 2-{row_offset - 1} are the previous content, untouched: this "
         f"file IS the base workbook with rows appended from {row_offset} on."]
        if base_rows else
        ["No base was merged in (--no-merge): these are this run's rows only, "
         "which is NOT safe to import on its own."],
        ["Rows whose (paper, structure, endpoint, model, D50) already existed "
         "were not appended twice — see the 'skipped' entries in Issues."],
        [],
        ["Column A holds the source PMID. It is blank in DB.xlsx, so the "
         "163-column layout is unchanged and rows paste in as-is."],
        ["Blank spacer columns (U, BM-BO, BR, DF-EC, EG, ER-EV, ...) are kept "
         "empty exactly as in the template."],
        ["The QC-formula block (EW-FE) is left empty on the new rows: those are "
         "the curator's cross-checks, not extracted variables. On carried-over "
         "rows it holds the value the formula last evaluated to, since a copied "
         "sheet cannot keep live formulas. Copy the formulas down again."],
        [],
        ["Check the Issues sheet before importing. 'error' rows will corrupt "
         "the DB if imported unchanged. 'error (fixed)' / 'warning (fixed)' "
         "rows need no action: the script repaired them, and the matching "
         "green 'fixed' row shows the before/after."],
    ]:
        rd.append(line)
    rd.column_dimensions["A"].width = 110

    wb.save(out_path)
    return unmapped


def convert(results_csv, db_template=DEFAULT_DB, out_path=None,
            normalize=False, verbose=True, base=None, merge=True, raw=False):
    """Reshape one results CSV into the DB's own layout. Returns a summary dict.

    This is the entry point main_pipeline.py calls at the end of every run, so
    each run leaves an import-ready .xlsx next to its CSV. Returns None (and
    writes nothing) for a header-only CSV, which a 0-row run produces.

    merge=True (the default) makes the output cumulative: the rows of `base`
    (default: the same DB.xlsx used for the layout, i.e. the last imported
    state) are copied out first and this run's rows are appended after them.
    The importer TRUNCATEs and rebuilds from a single workbook, so only a
    cumulative file can be imported without losing the existing database.
    merge=False writes this run's rows alone — useful to inspect one run, not
    to import.
    """
    results_csv = Path(results_csv)
    db_template = Path(db_template)
    if not results_csv.is_file():
        raise FileNotFoundError(f"Results CSV not found: {results_csv}")
    if not db_template.is_file():
        raise FileNotFoundError(f"DB template not found: {db_template}")
    base_path = Path(base) if base else db_template
    if merge and not base_path.is_file():
        raise FileNotFoundError(f"Base workbook not found: {base_path}")

    out = Path(out_path) if out_path else \
        results_csv.with_name(results_csv.stem + "_db_format.xlsx")

    raw_header, canon_to_col = read_db_layout(db_template)
    if verbose:
        print(f"Template : {db_template.name} — {len(raw_header)} columns, "
              f"{len(canon_to_col)} named")

    with results_csv.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        if verbose:
            print(f"  ⚠ {results_csv.name} has no data rows — no .xlsx written")
        return None

    articles = [r.get("Article", "") for r in rows]
    src_rowno = list(range(1, len(rows) + 1))
    if verbose:
        print(f"Results  : {results_csv.name} — {len(rows)} rows, "
              f"{len(set(articles))} articles")

    missing = [c for c in rows[0] if c != "Article" and c not in canon_to_col]
    if missing:
        print(f"  ⚠ {len(missing)} results column(s) have no DB column: {missing}",
              file=sys.stderr)

    issues = detect_issues(rows, articles)

    # ── carry the existing database forward ───────────────────────────
    base_rows: list = []
    base_name = ""
    if merge:
        base_rows = read_db_rows(base_path, len(raw_header))
        base_name = base_path.name
        if verbose:
            print(f"Base     : {base_name} — {len(base_rows)} row(s) carried over")

        known = {sig for sig in
                 (row_signature(lambda name, v=values: (
                     v[canon_to_col[name] - 1]
                     if name in canon_to_col and canon_to_col[name] <= len(v)
                     else None))
                  for _, values in base_rows) if sig}
        base_papers = Counter(sig[0] for sig in known)
        keep_rows, keep_articles, keep_srcno = [], [], []
        for row, article, srow in zip(rows, articles, src_rowno):
            sig = row_signature(lambda name, r=row, a=article: (
                pmid_of(a) if name == "PMID" else r.get(name, "")))
            if sig and sig in known:
                issues.append({
                    "row": srow, "article": article, "column": "",
                    "severity": "skipped", "issue": "already_in_database",
                    "detail": f"{sig[1] or '?'} / {sig[2] or '?'} / "
                              f"{sig[3] or '?'} (D50={sig[4] or '-'}) of paper "
                              f"{sig[0]} is already in {base_name} — not "
                              f"appended a second time"})
                continue
            if sig and sig[0] in base_papers:
                # Same paper, different (structure, endpoint, model, D50). It is
                # either a fit the curator never entered, or the same fit under
                # different wording — free-text endpoints make those two cases
                # indistinguishable here, and dropping a real fit is worse than
                # showing a near-duplicate, so the row is kept and flagged.
                issues.append({
                    "row": srow, "article": article, "column": "",
                    "severity": "warning", "issue": "paper_already_in_database",
                    "detail": f"paper {sig[0]} already has "
                              f"{base_papers[sig[0]]} row(s) in {base_name}; "
                              f"this row ({sig[1] or '?'} / {sig[2] or '?'} / "
                              f"{sig[3] or '?'}, D50={sig[4] or '-'}) is not one "
                              f"of them — check it is a new fit and not the same "
                              f"one worded differently"})
            # not added to `known`: two identical rows inside one run are an
            # extraction duplicate, reported by detect_issues/--normalize with
            # their own message, not a clash with the existing database.
            keep_rows.append(row)
            keep_articles.append(article)
            keep_srcno.append(srow)
        skipped = len(rows) - len(keep_rows)
        rows, articles, src_rowno = keep_rows, keep_articles, keep_srcno
        if verbose and skipped:
            print(f"           {skipped} run row(s) already in the base — skipped")

    # ── fix what can be fixed ─────────────────────────────────────────
    # The lossless tier runs unless --raw: those values are wrong in a way the
    # column itself defines, so shipping them unfixed only moves the error into
    # the database. The lossy tier waits for --normalize.
    fixes: list[dict] = []
    dropped: list[dict] = []
    if not raw:
        fixes += apply_safe_fixes(rows, articles, src_rowno)
        if normalize:
            fixes += apply_lossy_fixes(rows, articles, src_rowno)
            rows, articles, src_rowno, dropped = drop_duplicates(
                rows, articles, src_rowno)
            fixes += dropped
    mark_resolved(issues, fixes)
    issues += fixes
    if verbose and fixes:
        print(f"Fixed    : {len(fixes)} change(s)"
              + (f"; {len(dropped)} duplicate row(s) dropped -> "
                 f"{len(rows)} rows" if dropped else ""))

    unmapped = write_workbook(out, raw_header, canon_to_col, rows, articles,
                              src_rowno, issues, results_csv.name,
                              base_rows=base_rows, base_name=base_name,
                              base_path=base_path if merge else None)
    if unmapped:
        print(f"  ⚠ dropped values from unmapped column(s): {sorted(unmapped)}",
              file=sys.stderr)

    summary = {
        "out": out,
        "rows": len(rows),
        "carried": len(base_rows),
        "total": len(base_rows) + len(rows),
        "base": base_name,
        "skipped": sum(1 for i in issues if i["issue"] == "already_in_database"),
        "articles": len(set(articles)),
        # resolved detections are excluded: an error the script repaired is
        # not something the curator still has to go and do
        "errors": sum(1 for i in issues if i["severity"] == "error"
                      and not i.get("resolved")),
        "warnings": sum(1 for i in issues if i["severity"] == "warning"
                        and not i.get("resolved")),
        "fixed": sum(1 for i in issues if i["severity"] == "fixed"),
        "blocking": sorted({i["issue"] for i in issues
                            if i["severity"] == "error"
                            and not i.get("resolved")}),
        "unmapped": sorted(unmapped),
    }
    if verbose:
        print(f"Issues   : {summary['errors']} error(s), "
              f"{summary['warnings']} warning(s) still open"
              + (f" ({summary['fixed']} fixed automatically)"
                 if summary["fixed"] else ""))
        print(f"Written  : {out} — {summary['total']} row(s) "
              f"({summary['carried']} carried + {summary['rows']} new)")
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default="",
                    help="Pipeline results CSV (default: newest results_*.csv)")
    ap.add_argument("--db", default=str(DEFAULT_DB),
                    help="DB.xlsx used purely as the layout template")
    ap.add_argument("--out", default="",
                    help="Output .xlsx (default: <results-stem>_db_format.xlsx)")
    tier = ap.add_mutually_exclusive_group()
    tier.add_argument("--normalize", action="store_true",
                      help="Also apply the LOSSY repairs: blank a DOI claimed "
                           "by several articles, and collapse duplicate rows. "
                           "The lossless unit fixes run on every export "
                           "anyway.")
    tier.add_argument("--raw", action="store_true",
                      help="Apply no fix at all - a pure structural remap of "
                           "what the extraction produced. For measuring the "
                           "pipeline, not for preparing an import.")
    ap.add_argument("--base", default="",
                    help="Workbook whose rows are carried into the output, i.e. "
                         "the last state imported into the DB (default: --db). "
                         "Point it at the previous output to chain runs.")
    ap.add_argument("--no-merge", dest="merge", action="store_false",
                    help="Write only this run's rows. The result is NOT safe to "
                         "import: the importer rebuilds the DB from the file it "
                         "is given, so everything else would be lost.")
    args = ap.parse_args()

    if args.results:
        results = Path(args.results)
    else:
        found = sorted(RESULTS_DIR.glob("results_*.csv"))
        if not found:
            raise SystemExit(f"No results_*.csv in {RESULTS_DIR}")
        results = found[-1]

    try:
        summary = convert(results, Path(args.db),
                          Path(args.out) if args.out else None,
                          normalize=args.normalize, raw=args.raw,
                          base=Path(args.base) if args.base else None,
                          merge=args.merge)
    except (FileNotFoundError, ValueError) as e:
        raise SystemExit(str(e))
    if summary is None:
        raise SystemExit(f"{results} has no data rows")


if __name__ == "__main__":
    main()
