import argparse
import pandas as pd
import numpy as np
import re
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import shutil
from pathlib import Path

# ═══════════════════════════════════════════════════════════════
# 1. LOAD DATA
# ═══════════════════════════════════════════════════════════════

# Resolve all paths relative to THIS script's location, so the file is portable.
# Layout: <repo>/article_data_processing/data_extraction/evaluation/<this file>
#         <repo>/results/results_*.csv
EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = (EVAL_DIR / '..' / '..' / '..' / 'results').resolve()

# The three paths are arguments so the pipeline can point this at the exact CSV
# it just wrote and at a per-run report name. Called with none of them, the
# defaults below reproduce the original standalone behaviour: bundled DB.xlsx,
# newest results_*.csv, one fixed report file.
_parser = argparse.ArgumentParser(
    description='Compare a pipeline results CSV against the manual reference DB.')
_parser.add_argument(
    'pipeline_csv', nargs='?', default=None,
    help='Results CSV to evaluate (default: newest results_*.csv in results/).')
_parser.add_argument(
    '--manual-db', default=None,
    help='Manual reference database (default: the DB.xlsx next to this script).')
_parser.add_argument(
    '--out', default=None,
    help='Report to write (default: results/evaluation/data_extraction_evaluation.xlsx).')
_args = _parser.parse_args()

MANUAL_XLSX = Path(_args.manual_db) if _args.manual_db else EVAL_DIR / 'DB.xlsx'
OUTPUT_XLSX = (Path(_args.out) if _args.out
               else RESULTS_DIR / 'evaluation' / 'data_extraction_evaluation.xlsx')

# An explicit CSV beats "newest by mtime": picking by mtime is what let a run
# that extracted nothing get scored against a stale older CSV and report those
# old numbers as if they were new.
if _args.pipeline_csv:
    PIPELINE_CSV = Path(_args.pipeline_csv).resolve()
    if not PIPELINE_CSV.exists():
        raise FileNotFoundError(f'Results CSV not found: {PIPELINE_CSV}')
    _csv_origin = 'given'
else:
    _result_csvs = sorted(RESULTS_DIR.glob('results_*.csv'), key=lambda f: f.stat().st_mtime, reverse=True)
    if not _result_csvs:
        raise FileNotFoundError(f'No results_*.csv files found in {RESULTS_DIR}')
    PIPELINE_CSV = _result_csvs[0]
    _csv_origin = f'latest of {len(_result_csvs)} found'

if not MANUAL_XLSX.exists():
    raise FileNotFoundError(f'Manual reference database not found: {MANUAL_XLSX}')

print(f'Manual reference : {MANUAL_XLSX}')
print(f'Results folder   : {RESULTS_DIR}')
print(f'Pipeline CSV     : {PIPELINE_CSV.name}  ({_csv_origin})')
print(f'Output           : {OUTPUT_XLSX}')

manual = pd.read_excel(MANUAL_XLSX, sheet_name='DataToBeImported')
pipeline = pd.read_csv(PIPELINE_CSV)
# ═══════════════════════════════════════════════════════════════
# 2. NORMALIZATION MAPS & FUNCTIONS
# ═══════════════════════════════════════════════════════════════

# ── Structure normalization ──
STRUCTURE_MAP = {
    'parotid gland': 'parotid',
    'parotid glands': 'parotid',
    'parotids': 'parotid',
    'parotid': 'parotid',
    'lacrimal gland': 'lacrimal gland',
    'lacrimal glands': 'lacrimal gland',
    'salivary glands': 'salivary glands',
    'salivary gland': 'salivary glands',
}

# ── Model normalization ──
MODEL_MAP = {
    'lyman': 'lkb',
    'lkb': 'lkb',
    'lyman/lkb': 'lkb',
    'lyman-kutcher-burman': 'lkb',
    'seriality': 'seriality',
    'relative seriality': 'seriality',
    'rs': 'seriality',
    'critical volume': 'critical volume',
    'cv': 'critical volume',
    'critical-volume': 'critical volume',
}

# ── Endpoint normalization ──
ENDPOINT_MAP = {
    'xerostomia': 'xerostomia',
    'flow rate': 'xerostomia',
    'stimulated parotid flow rate < 25% of baseline': 'xerostomia',
    'dry eye': 'dry eye',
    'dry eyes': 'dry eye',
}

# ── RT technique normalization ──
RT_MAP = {
    '3dcrt': '3dcrt',
    '3d-crt': '3dcrt',
    '3d crt': '3dcrt',
    '3dcrt wbrt': '3dcrt',  # WBRT is an addition, base technique is 3DCRT
    'imrt': 'imrt',
    'imrt 3dcrt': 'imrt/3dcrt',
    '3dcrt imrt': 'imrt/3dcrt',
}

# ── Guideline normalization ──
GUIDELINE_MAP = {
    'not specified': None,
    'nr': None,
    'n/a': None,
}

# ── Boolean/Yes-No normalization ──
YES_NO_MAP = {
    '0': 'no', '0.0': 'no', 'n': 'no', 'no': 'no', 'none': 'no', 'false': 'no',
    '1': 'yes', '1.0': 'yes', 'y': 'yes', 'yes': 'yes', 'true': 'yes',
}

def normalize_boolean(val):
    n = normalize_generic(val)
    if n is None:
        return None
    key = n.lower().strip()
    return YES_NO_MAP.get(key, n.lower())

# ── URL normalization: extract DOI if present ──
def normalize_url(val):
    n = normalize_generic(val)
    if n is None:
        return None
    s = n.lower().strip()
    # Extract DOI from URL
    doi_match = re.search(r'(10\.\d{4,}/[^\s]+)', s)
    if doi_match:
        return doi_match.group(1).rstrip('/')
    return s

# ── Time normalization ──
def normalize_time(val):
    if pd.isna(val) or str(val).strip().lower() in ('nan', 'nr', 'n/a', ''):
        return None
    s = str(val).strip().lower()
    # "12 months post-rt" -> "12 m"
    s = re.sub(r'post[- ]?rt', '', s).strip()
    # "1 month" -> "1 m"
    s = re.sub(r'(\d+)\s*months?', r'\1 m', s)
    # "wk 6" stays
    s = re.sub(r'\s+', ' ', s).strip()
    return s if s else None

# ── Energy normalization: extract just the number(s) ──
def normalize_energy(val):
    if pd.isna(val) or str(val).strip().lower() in ('nan', 'nr', 'n/a', ''):
        return None
    s = str(val).strip()
    # Extract numbers (could be "6 MV" -> "6", or "6, 15" -> "6, 15")
    nums = re.findall(r'[\d.]+', s)
    if nums:
        return ', '.join(nums)
    return s

# ── Generic normalization ──
def normalize_generic(val):
    if pd.isna(val):
        return None
    s = str(val).strip()
    if s.lower() in ('nan', 'nr', 'n/a', 'not specified', 'not reported', ''):
        return None
    return s

def normalize_text_field(val):
    """Normalize long text fields like Title, Journal reference, etc."""
    n = normalize_generic(val)
    if n is None:
        return None
    s = n.lower()
    # Normalize dashes: en-dash, em-dash → hyphen
    s = s.replace('–', '-').replace('—', '-')
    # Normalize special chars
    s = s.replace('\u2019', "'").replace('\u2018', "'")
    s = s.replace('\u201c', '"').replace('\u201d', '"')
    # Expand common abbreviations for better matching
    abbrevs = [
        (r'\bradiat\b', 'radiation'), (r'\boncol\b', 'oncology'),
        (r'\bphys\b', 'physics'), (r'\bbiol\b', 'biology'),
        (r'\bint\b', 'international'), (r'\bj\b', 'journal'),
        (r'\brt\b', 'radiotherapy'), (r'\bmax\b', 'maximum'),
        (r'\bmed\b', 'medical'), (r'\bclin\b', 'clinical'),
        (r'\bther\b', 'therapy'), (r'\bsci\b', 'science'),
    ]
    for pattern, expansion in abbrevs:
        s = re.sub(pattern, expansion, s)
    # Strip extra dots that aren't decimal points (e.g., "int. j." → "int j")
    s = re.sub(r'\.(\s)', r'\1', s)  # dot followed by space → just space
    s = re.sub(r'\.\s*$', '', s)  # trailing dot
    # Strip extra whitespace and punctuation noise
    s = re.sub(r'\s+', ' ', s).strip()
    return s

# ── Column-specific normalizer registry ──
TEXT_COLS = {'Title', 'Journal reference', 'First Author', 'Endpoint description',
             'Concomitant Chemotherapy', 'Other treatments', 'FU duration',
             'FU periodicity', 'Objective assessment', 'Subjective Assessment',
             'Comments', 'Other comments', 'URL', 'Institution',
             'Fitting method', 'Structure segmentation description',
             'Model Description', 'Fields description', 'Clinical history',
             'Histologic finding', 'GTV /CTV Volume', 'PTV',
             'Total Dose Range', 'Dose calculation algorithm',
             'TPS name', 'TPS version', 'Imobilization system', 'Planning Image',
             'Other Imaging', 'Acessories', 'IGRT imaging', 'Date TT',
             'Tumour Site', 'Sublocation', 'AJCC stage', 'TMN Stage',
             'Overall Treatment Time', 'Tissue inhomogeneities corrections',
             'Treatment Unit', 'IGRT periodicity', 'Calculation grid /mm3',
             'Total prescription dose / Gy', 'Dose /fraction /Gy',
             'Age Range', 'Karnofsky Score(%)',
             'Guideline Link', 'Grade',
             'planning slice thickness /cm', 'slice thickness2 /cm',
             'Calculation grid /mm3', 'IGRT slice thickness /mm'}

def normalize_numeric(val):
    if pd.isna(val):
        return None
    try:
        f = float(val)
        if np.isnan(f) or np.isinf(f):
            return None
        return f
    except (ValueError, TypeError):
        s = str(val).strip().replace(',', '.')
        # Handle scientific notation like "10–4" or "10-4" meaning 1e-4
        sci_match = re.match(r'^10\s*[–\-]\s*(\d+)$', s)
        if sci_match:
            return 10 ** (-int(sci_match.group(1)))
        try:
            return float(s)
        except:
            return None

# ── Apply map-based normalization ──
def apply_map(val, mapping):
    n = normalize_generic(val)
    if n is None:
        return None
    key = n.lower().strip()
    return mapping.get(key, n.lower())

# ── Column-specific normalizer registry ──
NORMALIZERS = {
    'Structure': lambda v: apply_map(v, STRUCTURE_MAP),
    'Model': lambda v: apply_map(v, MODEL_MAP),
    'Endpoint': lambda v: apply_map(v, ENDPOINT_MAP),
    'RT technique': lambda v: apply_map(v, RT_MAP),
    'Guideline': lambda v: apply_map(v, GUIDELINE_MAP),
    'Time Model Endpoint Assessment': normalize_time,
    'Energy /MV or MeV': normalize_energy,
    'URL': normalize_url,
    'Concomitant Chemotherapy': normalize_boolean,
}

NUM_COLS = {'D50', 'm', 'n', 's', 'γ', 'k', 'AIC', 'χ2', 'p', 'AUC',
            'Mean Age', 'nb Male', 'nb Female', 'Nº of Patients (N)',
            'Nb fractions /wk', 'nb fractions / day', 'Year',
            '95%CI lower limit', '95%CI upper limit',
            '68%CI lower limit', '68%CI upper limit',
            'Veff',
            'α/β for correction of fractionation /Gy'}

def normalize_cell(val, col_name):
    """Normalize a cell value for comparison."""
    if col_name in NORMALIZERS:
        return NORMALIZERS[col_name](val)
    if col_name in NUM_COLS:
        return normalize_numeric(val)
    if col_name in TEXT_COLS:
        return normalize_text_field(val)
    return normalize_generic(val)

# ═══════════════════════════════════════════════════════════════
# 3. DOI NORMALIZATION & MATCHING
# ═══════════════════════════════════════════════════════════════
def normalize_doi(doi):
    s = str(doi).strip().lower()
    if s == 'nan':
        return None
    s = re.sub(r'^https?://doi\.org/', '', s)
    s = re.sub(r'^doi:\s*', '', s)
    return s

def doi_matches(d1, d2):
    if d1 is None or d2 is None:
        return False
    return d1 == d2 or d1.endswith(d2) or d2.endswith(d1)

manual['_doi'] = manual['DOI'].apply(normalize_doi)
pipeline['_doi'] = pipeline['DOI'].apply(normalize_doi)

# ═══════════════════════════════════════════════════════════════
# 4. FIND COMMON COLUMNS
# ═══════════════════════════════════════════════════════════════
def keep_col(c):
    return not any(c.startswith(s) for s in ['Unnamed', 'IGNORE']) and c != '_doi' and c != 'Article'

common_cols = sorted([c for c in pipeline.columns if c in manual.columns and keep_col(c)])
print(f"Common columns for comparison: {len(common_cols)}")

# ═══════════════════════════════════════════════════════════════
# 5. BUILD DOI PAIRS
# ═══════════════════════════════════════════════════════════════
pipeline_dois = set(pipeline['_doi'].dropna().unique())
manual_dois = set(manual['_doi'].dropna().unique())

doi_pairs = []
for pd_doi in pipeline_dois:
    for md_doi in manual_dois:
        if doi_matches(pd_doi, md_doi):
            doi_pairs.append((pd_doi, md_doi))
            break

print(f"Matched DOIs: {len(doi_pairs)}")
for p, m in doi_pairs:
    print(f"  Pipeline: {p} <-> Manual: {m}")

# ═══════════════════════════════════════════════════════════════
# 6. COMPARISON FUNCTIONS (post-normalization)
# ═══════════════════════════════════════════════════════════════
def compare_normalized(norm_p, norm_m, col_name):
    """Compare two already-normalized values.
    Returns: (status, detail)
    status: 'match', 'mismatch', 'both_empty', 'pipeline_only', 'manual_only'
    """
    if norm_p is None and norm_m is None:
        return 'both_empty', ''
    if norm_p is None and norm_m is not None:
        return 'manual_only', f'MISSING in pipeline (manual: {norm_m})'
    if norm_p is not None and norm_m is None:
        return 'pipeline_only', f'EXTRA in pipeline: {norm_p}'

    # Both have values — compare
    if col_name in NUM_COLS:
        if isinstance(norm_p, (int, float)) and isinstance(norm_m, (int, float)):
            if norm_m == 0:
                if norm_p == 0:
                    return 'match', ''
                return 'mismatch', f'P:{norm_p} vs M:{norm_m}'
            rel_diff = abs(norm_p - norm_m) / max(abs(norm_m), 1e-10)
            abs_diff = abs(norm_p - norm_m)
            # Match if within 5% relative OR within small absolute threshold
            # (abs threshold helps for small params like γ, m)
            if rel_diff < 0.05 or abs_diff < 0.03:
                return 'match', ''
            return 'mismatch', f'P:{norm_p} vs M:{norm_m}'
        # One couldn't be parsed as number — fall through to string
        sp = str(norm_p).strip().lower()
        sm = str(norm_m).strip().lower()
        if sp == sm:
            return 'match', ''
        return 'mismatch', f'P:{norm_p} vs M:{norm_m}'

    # String compare (already normalized)
    sp = str(norm_p).strip().lower()
    sm = str(norm_m).strip().lower()

    if sp == sm:
        return 'match', ''

    # Containment check (one is substring of the other)
    if sp in sm or sm in sp:
        return 'match', ''

    # Token overlap for text fields — if >65% of words match, consider it a match
    if col_name in TEXT_COLS or col_name in ('Title', 'Journal reference', 'First Author'):
        tokens_p = set(re.findall(r'\w+', sp))
        tokens_m = set(re.findall(r'\w+', sm))
        if tokens_p and tokens_m:
            overlap = len(tokens_p & tokens_m) / max(len(tokens_p | tokens_m), 1)
            if overlap >= 0.65:
                return 'match', ''

        # For short strings (author names etc.), check edit distance ratio
        if len(sp) < 30 and len(sm) < 30:
            # Simple character-level similarity
            common_chars = sum(1 for a, b in zip(sp, sm) if a == b)
            char_ratio = common_chars / max(len(sp), len(sm), 1)
            if char_ratio >= 0.85:
                return 'match', ''

    return 'mismatch', f'P:{norm_p} vs M:{norm_m}'

# ═══════════════════════════════════════════════════════════════
# 7. ROW MATCHING (uses normalized values)
# ═══════════════════════════════════════════════════════════════
# Weights for matching: higher = more important for identity
MATCH_WEIGHTS = {
    'Structure': 5,
    'Model': 5,
    'Endpoint': 4,
    'Endpoint description': 3,
    'Nº of Patients (N)': 2,
    'Time Model Endpoint Assessment': 2,
    'RT technique': 2,
    'D50': 2,
    'γ': 1,
    'm': 1,
    'n': 1,
    's': 1,
    'k': 1,
}

def row_similarity(p_row, m_row):
    score = 0
    total = 0
    for c, w in MATCH_WEIGHTS.items():
        if c not in p_row.index or c not in m_row.index:
            continue
        n_p = normalize_cell(p_row.get(c), c)
        n_m = normalize_cell(m_row.get(c), c)
        status, _ = compare_normalized(n_p, n_m, c)
        if status == 'match':
            score += w
            total += w
        elif status == 'mismatch':
            total += w  # penalize
        # both_empty: skip (no info)
    return score / max(total, 1)

def match_rows(p_df, m_df):
    """Greedy best-match row pairing."""
    p_indices = list(p_df.index)
    m_indices = list(m_df.index)

    if not p_indices and not m_indices:
        return []

    scores = []
    for pi in p_indices:
        for mi in m_indices:
            sim = row_similarity(p_df.loc[pi], m_df.loc[mi])
            scores.append((sim, pi, mi))

    scores.sort(key=lambda x: -x[0])

    pairs = []
    used_p = set()
    used_m = set()

    for sim, pi, mi in scores:
        if pi in used_p or mi in used_m:
            continue
        if sim > 0.15:
            pairs.append((pi, mi, sim))
            used_p.add(pi)
            used_m.add(mi)

    for pi in p_indices:
        if pi not in used_p:
            pairs.append((pi, None, 0))
    for mi in m_indices:
        if mi not in used_m:
            pairs.append((None, mi, 0))

    return pairs

# ═══════════════════════════════════════════════════════════════
# 8. MAIN COMPARISON LOOP
# ═══════════════════════════════════════════════════════════════
all_comparisons = []
stats = {'match': 0, 'mismatch': 0, 'both_empty': 0, 'pipeline_only': 0, 'manual_only': 0}
# Same counters restricted to rows that FOUND a partner. Precision and recall are
# computed from these, because a row with no partner says nothing about how well a
# value is transcribed, only that the row was never found. Row recall is reported
# separately, from the pair counts.
paired_stats = {'match': 0, 'mismatch': 0, 'both_empty': 0, 'pipeline_only': 0, 'manual_only': 0}
col_stats = {c: {'match': 0, 'mismatch': 0, 'both_empty': 0, 'pipeline_only': 0, 'manual_only': 0} for c in common_cols}
doi_stats = {}

total_matched_rows = 0
total_unmatched_pipeline = 0
total_unmatched_manual = 0

for p_doi, m_doi in doi_pairs:
    p_rows = pipeline[pipeline['_doi'] == p_doi].copy()
    m_rows = manual[manual['_doi'] == m_doi].copy()

    pairs = match_rows(p_rows, m_rows)

    doi_key = p_doi
    doi_stats[doi_key] = {'matched_pairs': 0, 'unmatched_pipeline': 0, 'unmatched_manual': 0,
                          'match': 0, 'mismatch': 0, 'total_cells': 0,
                          'pipeline_only': 0, 'manual_only': 0, 'both_empty': 0}

    for p_idx, m_idx, sim_score in pairs:
        if p_idx is not None and m_idx is not None:
            total_matched_rows += 1
            doi_stats[doi_key]['matched_pairs'] += 1
        elif p_idx is not None:
            total_unmatched_pipeline += 1
            doi_stats[doi_key]['unmatched_pipeline'] += 1
        else:
            total_unmatched_manual += 1
            doi_stats[doi_key]['unmatched_manual'] += 1

        for col in common_cols:
            raw_p = p_rows.loc[p_idx, col] if p_idx is not None and col in p_rows.columns else None
            raw_m = m_rows.loc[m_idx, col] if m_idx is not None and col in m_rows.columns else None

            norm_p = normalize_cell(raw_p, col) if p_idx is not None else None
            norm_m = normalize_cell(raw_m, col) if m_idx is not None else None

            # A row with no partner still has to be judged column by column. It
            # used to be stamped 'manual_only' (or 'pipeline_only') across all 86
            # columns, including the ones its own side left blank, so a curated row
            # filling 20 columns was scored as 86 values the pipeline had missed.
            # In the 2026-08-26 run that turned 1602 empty-on-both-sides cells into
            # failures to extract a value that does not exist. A column is only a
            # miss when the other side actually wrote something there.
            if p_idx is None:
                if norm_m is None:
                    status, detail = 'both_empty', ''
                else:
                    status = 'manual_only'
                    detail = f'Row only in manual (manual: {norm_m})'
            elif m_idx is None:
                if norm_p is None:
                    status, detail = 'both_empty', ''
                else:
                    status = 'pipeline_only'
                    detail = f'Row only in pipeline (pipeline: {norm_p})'
            else:
                status, detail = compare_normalized(norm_p, norm_m, col)

            stats[status] += 1
            col_stats[col][status] += 1
            if p_idx is not None and m_idx is not None:
                paired_stats[status] += 1

            if status in ('match', 'mismatch'):
                doi_stats[doi_key]['total_cells'] += 1
                doi_stats[doi_key][status] += 1
            elif status == 'pipeline_only':
                doi_stats[doi_key]['pipeline_only'] += 1
            elif status == 'manual_only':
                doi_stats[doi_key]['manual_only'] += 1
            elif status == 'both_empty':
                doi_stats[doi_key]['both_empty'] += 1

            all_comparisons.append({
                'DOI': doi_key,
                'Pipeline Row': p_idx,
                'Manual Row': m_idx,
                'Match Score': f'{sim_score:.2f}' if p_idx is not None and m_idx is not None else 'N/A',
                'Column': col,
                'Pipeline Raw': str(raw_p) if raw_p is not None and not (isinstance(raw_p, float) and np.isnan(raw_p)) else '',
                'Manual Raw': str(raw_m) if raw_m is not None and not (isinstance(raw_m, float) and np.isnan(raw_m)) else '',
                'Pipeline Normalized': str(norm_p) if norm_p is not None else '',
                'Manual Normalized': str(norm_m) if norm_m is not None else '',
                'Status': status,
                'Detail': detail
            })

# ═══════════════════════════════════════════════════════════════
# 9. BUILD OUTPUT XLSX
# ═══════════════════════════════════════════════════════════════
wb = Workbook()

# Styles
hdr_font = Font(name='Arial', bold=True, size=11, color='FFFFFF')
hdr_fill = PatternFill('solid', fgColor='2F5496')
sub_font = Font(name='Arial', bold=True, size=10)
sub_fill = PatternFill('solid', fgColor='D6E4F0')
norm_font = Font(name='Arial', size=10)
green = PatternFill('solid', fgColor='C6EFCE')
red = PatternFill('solid', fgColor='FFC7CE')
yellow = PatternFill('solid', fgColor='FFEB9C')
blue_light = PatternFill('solid', fgColor='B4C6E7')
gray = PatternFill('solid', fgColor='E0E0E0')
border = Border(left=Side('thin'), right=Side('thin'), top=Side('thin'), bottom=Side('thin'))

def write_header(ws, headers, row=1):
    for i, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font = hdr_font
        c.fill = hdr_fill
        c.alignment = Alignment(horizontal='center', wrap_text=True)
        c.border = border

def write_row(ws, values, row, fills=None):
    for i, v in enumerate(values, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.font = norm_font
        c.border = border
        if fills and i-1 < len(fills) and fills[i-1]:
            c.fill = fills[i-1]

def auto_width(ws, headers, min_w=12, max_w=40):
    for i in range(1, len(headers)+1):
        ws.column_dimensions[get_column_letter(i)].width = min(max(min_w, len(str(headers[i-1]))+4), max_w)

# ─── Sheet 1: Summary ───
ws = wb.active
ws.title = 'Summary'

ws.merge_cells('A1:E1')
ws['A1'] = 'Pipeline Evaluation Report — With Normalization'
ws['A1'].font = Font(name='Arial', bold=True, size=14, color='2F5496')

r = 3
ws[f'A{r}'] = 'Data Overview'
ws[f'A{r}'].font = Font(name='Arial', bold=True, size=12, color='2F5496')
r += 1

overview = [
    ('Pipeline total rows', len(pipeline)),
    ('Manual total rows', len(manual)),
    ('Pipeline unique DOIs', len(pipeline_dois)),
    ('Manual unique DOIs', len(manual_dois)),
    ('Matched DOIs for evaluation', len(doi_pairs)),
    ('', ''),
    ('Pipeline rows in matched DOIs', sum(len(pipeline[pipeline['_doi']==p]) for p,_ in doi_pairs)),
    ('Manual rows in matched DOIs', sum(len(manual[manual['_doi']==m]) for _,m in doi_pairs)),
    ('Row pairs matched', total_matched_rows),
    ('Pipeline rows unmatched (extra)', total_unmatched_pipeline),
    ('Manual rows unmatched (missing)', total_unmatched_manual),
    ('', ''),
    ('Common columns compared', len(common_cols)),
]
for label, val in overview:
    if label:
        ws[f'A{r}'] = label
        ws[f'A{r}'].font = norm_font
        ws[f'B{r}'] = val
        ws[f'B{r}'].font = Font(name='Arial', bold=True, size=10)
    r += 1

r += 1
ws[f'A{r}'] = 'Cell-Level Results (matched row pairs only, non-empty cells)'
ws[f'A{r}'].font = Font(name='Arial', bold=True, size=12, color='2F5496')
r += 1

filled_total = stats['match'] + stats['mismatch'] + stats['pipeline_only'] + stats['manual_only'] + stats['both_empty']
good_total = stats['match'] + stats['both_empty'] + stats['pipeline_only']
bad_total = stats['mismatch'] + stats['manual_only']
accuracy_strict = good_total / max(good_total + bad_total, 1) * 100

cell_rows = [
    ('Match (normalized values agree)', stats['match'], stats['match']/max(filled_total,1)*100, green, 'GOOD'),
    ('Both empty', stats['both_empty'], stats['both_empty']/max(filled_total,1)*100, green, 'GOOD'),
    ('Pipeline only (extra data found)', stats['pipeline_only'], stats['pipeline_only']/max(filled_total,1)*100, green, 'GOOD'),
    ('Mismatch (wrong value)', stats['mismatch'], stats['mismatch']/max(filled_total,1)*100, red, 'BAD'),
    ('Manual only (pipeline missed)', stats['manual_only'], stats['manual_only']/max(filled_total,1)*100, red, 'BAD'),
]

ws.cell(row=r, column=1, value='Category').font = sub_font
ws.cell(row=r, column=2, value='Count').font = sub_font
ws.cell(row=r, column=3, value='% of total').font = sub_font
ws.cell(row=r, column=4, value='Verdict').font = sub_font
for c in ws[f'A{r}:D{r}'][0]:
    c.fill = sub_fill
    c.border = border
r += 1

for label, count, pct, fill, verdict in cell_rows:
    ws.cell(row=r, column=1, value=label).font = norm_font
    ws.cell(row=r, column=1).fill = fill
    ws.cell(row=r, column=1).border = border
    ws.cell(row=r, column=2, value=count).font = norm_font
    ws.cell(row=r, column=2).border = border
    ws.cell(row=r, column=3, value=f'{pct:.1f}%').font = norm_font
    ws.cell(row=r, column=3).border = border
    ws.cell(row=r, column=4, value=verdict).font = Font(name='Arial', bold=True, size=10)
    ws.cell(row=r, column=4).fill = fill
    ws.cell(row=r, column=4).border = border
    r += 1

r += 1
ws[f'A{r}'] = 'OVERALL ACCURACY (good / total)'
ws[f'A{r}'].font = Font(name='Arial', bold=True, size=11)
ws[f'B{r}'] = f'{accuracy_strict:.1f}%'
ws[f'B{r}'].font = Font(name='Arial', bold=True, size=16, color='2F5496')
r += 1
ws[f'A{r}'] = f'GOOD cells: {good_total}  |  BAD cells: {bad_total}'
ws[f'A{r}'].font = Font(name='Arial', size=10, color='666666')

# ── Precision / recall, and row recall ───────────────────────────
# The accuracy above answers "how much of the curated database did one run
# reproduce", so a curated row that was never found drags it down across every
# column at once. That is a real result but it is a RECALL result, and reading it
# as a transcription score understates the extraction. The three figures below
# separate the two questions: how many fits were found at all, and how good the
# values are once a fit HAS been found.
p_match = paired_stats['match']
p_mis = paired_stats['mismatch']
p_only = paired_stats['pipeline_only']
m_only = paired_stats['manual_only']
pipe_filled = p_match + p_mis + p_only          # cells the pipeline wrote
cur_filled = p_match + p_mis + m_only           # cells the curator wrote
row_recall = total_matched_rows / max(total_matched_rows + total_unmatched_manual, 1) * 100
# A value only the pipeline has is not counted as an error: curators fill only the
# fields they consider useful, so a blank of theirs is not evidence of invention.
precision = (p_match + p_only) / max(pipe_filled, 1) * 100
precision_strict = p_match / max(pipe_filled, 1) * 100
recall = p_match / max(cur_filled, 1) * 100

r += 2
ws[f'A{r}'] = 'Row Recall and Cell-Level Precision / Recall'
ws[f'A{r}'].font = Font(name='Arial', bold=True, size=12, color='2F5496')
r += 1
pr_rows = [
    ('ROW RECALL (curated fits that were found)',
     f'{row_recall:.1f}%', f'{total_matched_rows} of {total_matched_rows + total_unmatched_manual}'),
    ('', '', ''),
    ('Cells the pipeline filled (paired rows)', pipe_filled, ''),
    ('Cells the curator filled (paired rows)', cur_filled, ''),
    ('PRECISION (agree + curator left blank)', f'{precision:.1f}%',
     f'{p_match + p_only} of {pipe_filled}'),
    ('PRECISION, strict (agree only)', f'{precision_strict:.1f}%', f'{p_match} of {pipe_filled}'),
    ('RECALL (curator values reproduced)', f'{recall:.1f}%', f'{p_match} of {cur_filled}'),
]
for label, val, note in pr_rows:
    if label:
        ws.cell(row=r, column=1, value=label).font = (
            Font(name='Arial', bold=True, size=10) if label.split()[0].isupper() else norm_font)
        ws.cell(row=r, column=2, value=val).font = Font(name='Arial', bold=True, size=10)
        if note:
            ws.cell(row=r, column=3, value=note).font = Font(name='Arial', size=9, color='666666')
    r += 1

ws.column_dimensions['A'].width = 48
ws.column_dimensions['B'].width = 18
ws.column_dimensions['C'].width = 15

# ─── Sheet 2: Per-Column Accuracy ───
ws_col = wb.create_sheet('Column Accuracy')
col_headers = ['Column', 'Match', 'Both Empty', 'Pipeline Only', 'Mismatch', 'Manual Only',
               'Good', 'Bad', 'Accuracy %']
write_header(ws_col, col_headers)

r = 2
for col_name in common_cols:
    cs = col_stats[col_name]
    mc, mi, po, mo, be = cs['match'], cs['mismatch'], cs['pipeline_only'], cs['manual_only'], cs['both_empty']
    good = mc + be + po
    bad = mi + mo
    acc = good / max(good + bad, 1) * 100
    vals = [col_name, mc, be, po, mi, mo, good, bad, f'{acc:.1f}%']
    fill_acc = green if acc >= 80 else (yellow if acc >= 50 else red)
    fills = [None, green if mc else None, green if be else None, green if po else None,
             red if mi else None, red if mo else None, None, None, fill_acc]
    write_row(ws_col, vals, r, fills)
    r += 1

auto_width(ws_col, col_headers, min_w=14, max_w=40)

# ─── Sheet 3: Per-DOI Accuracy ───
ws_doi = wb.create_sheet('DOI Accuracy')
doi_headers = ['DOI', 'Matched Pairs', 'Extra Pipeline', 'Missing Manual',
               'Good Cells', 'Bad Cells', 'Accuracy %']
write_header(ws_doi, doi_headers)

r = 2
for doi_key, ds in doi_stats.items():
    # Recalculate per user's rules: good = match + both_empty_for_doi + pipeline_only
    # We need both_empty per DOI — get it from col_stats or recount
    doi_good = ds['match'] + ds.get('both_empty', 0) + ds['pipeline_only']
    doi_bad = ds['mismatch'] + ds['manual_only']
    acc = doi_good / max(doi_good + doi_bad, 1) * 100
    vals = [doi_key, ds['matched_pairs'], ds['unmatched_pipeline'], ds['unmatched_manual'],
            doi_good, doi_bad, f'{acc:.1f}%']
    fill_acc = green if acc >= 80 else (yellow if acc >= 50 else red)
    fills = [None]*6 + [fill_acc]
    write_row(ws_doi, vals, r, fills)
    r += 1

auto_width(ws_doi, doi_headers, min_w=14, max_w=45)

# ─── Sheet 4: Differences Only ───
ws_diff = wb.create_sheet('Differences')
diff_headers = ['DOI', 'Pipe Row#', 'Manual Row#', 'Match Score', 'Column',
                'Pipeline Raw', 'Manual Raw', 'Pipeline Normalized', 'Manual Normalized', 'Status']
write_header(ws_diff, diff_headers)

r = 2
for comp in all_comparisons:
    if comp['Status'] not in ('mismatch', 'manual_only'):
        continue
    vals = [comp['DOI'], comp['Pipeline Row'], comp['Manual Row'], comp['Match Score'],
            comp['Column'], comp['Pipeline Raw'], comp['Manual Raw'],
            comp['Pipeline Normalized'], comp['Manual Normalized'], comp['Status']]
    status = comp['Status']
    row_fill = red if status == 'mismatch' else yellow  # manual_only
    fills = [row_fill]*len(vals)
    write_row(ws_diff, vals, r, fills)
    r += 1

auto_width(ws_diff, diff_headers, min_w=14, max_w=45)

# ─── Sheet 5: Full Comparison ───
ws_full = wb.create_sheet('Full Comparison')
full_headers = ['DOI', 'Pipe Row#', 'Manual Row#', 'Match Score', 'Column',
                'Pipeline Raw', 'Manual Raw', 'Pipeline Normalized', 'Manual Normalized', 'Status']
write_header(ws_full, full_headers)

r = 2
for comp in all_comparisons:
    vals = [comp['DOI'], comp['Pipeline Row'], comp['Manual Row'], comp['Match Score'],
            comp['Column'], comp['Pipeline Raw'], comp['Manual Raw'],
            comp['Pipeline Normalized'], comp['Manual Normalized'], comp['Status']]
    status = comp['Status']
    fill_map = {'match': green, 'mismatch': red, 'manual_only': yellow,
                'pipeline_only': blue_light, 'both_empty': gray}
    row_fill = fill_map.get(status, None)
    fills = [row_fill]*len(vals)
    write_row(ws_full, vals, r, fills)
    r += 1

auto_width(ws_full, full_headers, min_w=14, max_w=45)

# ─── Sheet 6: Normalization Log ───
ws_norm = wb.create_sheet('Normalization Log')
norm_headers = ['Column', 'Raw Pipeline Value', 'Normalized Pipeline', 'Raw Manual Value', 'Normalized Manual', 'Effect']
write_header(ws_norm, norm_headers)

seen = set()
r = 2
for comp in all_comparisons:
    col = comp['Column']
    rp = comp['Pipeline Raw']
    rm = comp['Manual Raw']
    np_ = comp['Pipeline Normalized']
    nm_ = comp['Manual Normalized']
    key = (col, rp, rm)
    if key in seen:
        continue
    if rp == np_ and rm == nm_:
        continue
    seen.add(key)
    effect = 'Normalized to match' if np_ == nm_ and rp != rm and np_ != '' and nm_ != '' else 'Normalization applied'
    vals = [col, rp, np_, rm, nm_, effect]
    fill = green if np_ == nm_ and np_ != '' else None
    fills = [None, None, fill, None, fill, fill]
    write_row(ws_norm, vals, r, fills)
    r += 1

auto_width(ws_norm, norm_headers, min_w=14, max_w=45)

# ─── Sheet 7: Highlighted Pipeline Data ───
ws_hl = wb.create_sheet('Pipeline Data Highlighted')

# Build lookup: (pipeline_row_idx, column_name) → status
cell_status_lookup = {}
for comp in all_comparisons:
    p_idx = comp['Pipeline Row']
    col = comp['Column']
    if p_idx is not None:
        cell_status_lookup[(p_idx, col)] = comp['Status']

# Get pipeline rows for matched DOIs only
matched_p_dois = [p for p, _ in doi_pairs]
pipe_matched = pipeline[pipeline['_doi'].isin(matched_p_dois)].copy()

# Write headers
pipe_cols = [c for c in pipeline.columns if c != '_doi']
for i, h in enumerate(pipe_cols, 1):
    c = ws_hl.cell(row=1, column=i, value=h)
    c.font = hdr_font
    c.fill = hdr_fill
    c.alignment = Alignment(horizontal='center', wrap_text=True)
    c.border = border

# Determine good/bad status per user rules
def status_to_fill(status):
    if status == 'pipeline_only':
        return yellow  # GOOD (extra data found) — highlighted separately
    if status in ('match', 'both_empty'):
        return green  # GOOD
    elif status in ('mismatch', 'manual_only'):
        return red    # BAD
    return None

# Write data rows
r = 2
for orig_idx in pipe_matched.index:
    for i, col in enumerate(pipe_cols, 1):
        val = pipe_matched.loc[orig_idx, col]
        cell_val = val if not (isinstance(val, float) and np.isnan(val)) else ''
        c = ws_hl.cell(row=r, column=i, value=cell_val)
        c.font = norm_font
        c.border = border

        # Apply coloring if this cell was compared
        status = cell_status_lookup.get((orig_idx, col))
        if status:
            fill = status_to_fill(status)
            if fill:
                c.fill = fill
    r += 1

# Auto-width
for i, col in enumerate(pipe_cols, 1):
    ws_hl.column_dimensions[get_column_letter(i)].width = min(max(12, len(str(col))+2), 30)

# Freeze top row
ws_hl.freeze_panes = 'A2'

# Save
OUTPUT_XLSX.parent.mkdir(parents=True, exist_ok=True)
out_path = str(OUTPUT_XLSX)
wb.save(out_path)

print(f"\n{'='*60}")
print(f"PIPELINE EVALUATION RESULTS (with normalization)")
print(f"{'='*60}")
print(f"DOIs evaluated:        {len(doi_pairs)}")
print(f"Matched row pairs:     {total_matched_rows}")
print(f"Extra pipeline rows:   {total_unmatched_pipeline}")
print(f"Missing manual rows:   {total_unmatched_manual}")
print(f"")
print(f"GOOD (match+both_empty+pipe_only): {good_total}")
print(f"BAD  (mismatch+manual_only):       {bad_total}")
print(f"")
print(f"  Match:          {stats['match']}")
print(f"  Both empty:     {stats['both_empty']}")
print(f"  Pipeline only:  {stats['pipeline_only']}")
print(f"  Mismatch:       {stats['mismatch']}")
print(f"  Manual only:    {stats['manual_only']}")
print(f"")
print(f"ACCURACY:  {accuracy_strict:.1f}%")
print(f"ROW RECALL: {row_recall:.1f}%  ({total_matched_rows} of "
      f"{total_matched_rows + total_unmatched_manual} curated fits found)")
print(f"PRECISION: {precision:.1f}%   RECALL: {recall:.1f}%   (cell level, paired rows)")
print(f"{'='*60}")