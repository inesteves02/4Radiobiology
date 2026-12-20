import pandas as pd
import math
import urllib.parse
from sqlalchemy import create_engine, text
import atexit
import os
import sys
import time
import pymysql
import re
from contextlib import contextmanager

# la console Windows (cp1252) ne supporte pas certains caractères des prints (ex: →)
sys.stdout.reconfigure(encoding="utf-8")

# --local (XAMPP, par défaut) ou --prod (FCUL, VPN obligatoire) — voir db_config.py
from db_config import get_engine
engine = get_engine(destructive=True)  # empties + refills : confirmation demandée avec --prod

# ── the whole import is ONE transaction ───────────────────────────────────
# This script empties every table before refilling it. Split over one
# transaction per step, a failure halfway (a missing Structure ending in a
# foreign-key error is the realistic one) left the database wiped and only
# partly reloaded, with no way back. Now nothing is committed until the last
# table is in: any error rolls the database back to exactly what it was.
#
# Two MariaDB rules make this work and both are load-bearing:
#   * TRUNCATE is DDL and CANNOT be rolled back, so the reset below uses
#     DELETE FROM, which can.
#   * any DDL implicitly commits the open transaction, so the treatmentplan
#     migration has to run here, before the transaction starts.
with engine.begin() as _ddl:
    # explicit model<->plan link this script fills in (treatmentplan.idStudiedModel).
    # Production may predate it, and this script only empties/inserts -- it doesn't
    # create schema -- so add it here. Idempotent (MariaDB IF NOT EXISTS).
    _ddl.execute(text("ALTER TABLE treatmentplan ADD COLUMN IF NOT EXISTS idStudiedModel int(11) DEFAULT NULL"))
    _ddl.execute(text("ALTER TABLE treatmentplan ADD INDEX IF NOT EXISTS idStudiedModel (idStudiedModel)"))

_conn = engine.connect()
_tx = _conn.begin()


@contextmanager
def db_step():
    """Yield the shared connection. Each step used to open its own transaction."""
    yield _conn


@atexit.register
def _rollback_if_incomplete():
    """Undo everything unless the import reached its final commit."""
    if _tx.is_active:
        _tx.rollback()
        print("\nImport interrupted -> rolled back. The database is unchanged.")

def split_range(value, value2):
    # print("the value is", value)
    # print("the value2 is", value2)

    if isinstance(value, (int, float)) and isinstance(value2, (int, float)):
        return float(value), float(value2)

    if isinstance(value, (int, float)) and pd.isna(value2):
        return float(value), None
    
    if not isinstance(value, str):
        return None, None

    value = value.strip().replace(',', '.')
    value = value.replace('–', '-').replace('—', '-')  # <-- ici on gère les tirets spéciaux

    
    if '-' in value and pd.isna(value2):
        parts = value.split('-')
        try:
            val1 = float(parts[0].strip())
            val2 = float(parts[1].strip())
            return val1, val2
        except ValueError:
            return None, None
   
    try:
            return float(value), value2 if isinstance(value2, (int, float)) else None
    except ValueError:
            return None, None


def excel_col_to_index(col_letter):
    col_letter = col_letter.upper()
    index = 0
    for char in col_letter:
        index = index * 26 + (ord(char) - ord('A') + 1)
    return index - 1 

def safe_float(val):
    original_val = val
    if pd.isna(val):
        return None
    try:
        val_str = str(val).replace(',', '.').strip()
        new_value = float(val_str)
        if math.isinf(new_value):  # Si la valeur est inf ou -inf
            return 9999
        return new_value
    except (ValueError, TypeError):
        return None

def safe_int(val):
    original_val = val
    if pd.isna(val):
        return None
    try:
        val_str = str(val).replace(',', '.').strip()
        new_value = int(val_str)
        return new_value
    except(ValueError, TypeError):
        return None  

def safe_none(val):
    if pd.isna(val):
        return None
    return val

def safe_boolean(val):
    if pd.isna(val) or val is None:
        return None
    
    val_str = str(val).strip().lower()
    
    if val_str in ['yes', 'true', '1', 'oui']:
        return True
    elif val_str in ['no', 'false', '0', 'non']:
        return False
    else:
        return None  

def extract_country(text):
    if not isinstance(text, str):
        return None
    
    text = text.lower()
    
    mapping = {
        "germany": "Germany",
        "suécia": "Sweden",
        "estocolmo": "Sweden",
        "sweden": "Sweden",
        "michigan": "USA",
        "florida": "USA",
        "texas": "USA",
        "utmb": "USA",
        "anderson": "USA",
        "galveston": "USA",
        "university of michigan": "USA",
        "university of texas": "USA",
        "karolinska": "Sweden",
        "taiwan": "Taiwan",
        "china": "China",
        "shandong": "China",
        "korea": "South Korea",
        "netherlands": "Netherlands",
        "utrecht": "Netherlands",
        "heidelberg": "Germany",
        "canada": "Canada",
        "princess margaret": "Canada",
        "hospital tenon": "France",
        "paris": "France"
    }

    for keyword, country in mapping.items():
        if keyword in text:
            return country

    return None
def map_algorithm(excel_value):
    if not isinstance(excel_value, str):
        return None
    v = excel_value.lower()
    if v == 'nr':
        return None
    elif 'pencil beam' in v:
        return 'pencilBeams'
    elif 'convolution' in v or 'adaptive convolve' in v:
        # On suppose que ça correspond à collapsedCone
        return 'collapsedCone'
    elif 'aaa' in v:
        return 'AAA'
    else:
        return None  # Par défaut

def parse_age_range(val):
    if pd.isna(val):
        return (None, None)
    
    val = str(val).strip()
    
    if val.upper() == "NR" or val == "":
        return (None, None)

    val = val.replace('–', '-').replace('—', '-').replace('−', '-')

    match = re.match(r'^\s*(\d{1,3})\s*-\s*(\d{1,3})\s*$', val)
    
    if match:
        age_min = int(match.group(1))
        age_max = int(match.group(2))
        return (age_min, age_max)
    else:
        return (None, None)
      
def days_in_month(year, month):
    """Number of days in that month, Gregorian leap years included."""
    if month == 2:
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        return 29 if leap else 28
    return 30 if month in (4, 6, 9, 11) else 31


def parse_institution_period(raw):
    """Read the accrual period cell (Excel column BQ) -> (startDate, endDate, problem).

    The cell is free text typed by hand and comes in a dozen shapes:
        "2021"                                 a single year
        "1964-2000", "2018-2020"               a year range (hyphen or en dash)
        "April 2006 to February 2012"          month names, "to" as the separator
        "December 2020 - May 2022"
        "2006-06-2025-03", "2023-08-23"        ISO year-month / full ISO date
        "2007-2021 (UMCG), 2015-2021 (MDACC)"  two periods, one per centre
        "1990s"                                a decade
    Guessing the separator (what the previous version did) breaks on all of the
    last four: "to" is not a separator it knew, and splitting "2023-08-23" on its
    hyphens turned an ISO date into the range 2023 -> 1900-01-08 with no warning.
    So instead of splitting, scan the string for every date-shaped token and keep
    the earliest and the latest: that is the period the row covers, whatever the
    wording around it. Each token widens to the span it stands for, so a start
    takes the first day of its year/month and an end the last one
    ("1964-2000" -> 1964-01-01 .. 2000-12-31, as the single-year case already did).

    `problem` is None when the cell was read (or was simply empty); otherwise it
    is a short reason for the caller to print, and both dates come back None.
    """
    MONTHS = {m: n for n, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun",
         "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

    # Longest shapes first, so "2021-05-01" is read as one date and not as the
    # year 2021; the lookarounds stop a token from being cut out of a longer run
    # of digits ("2006-06-2025-03" must not start with "2006-06-20").
    token_re = re.compile(r"""
          (?P<iso>   (?<!\d)(?P<iso_y>\d{4})-(?P<iso_m>0[1-9]|1[0-2])-(?P<iso_d>0[1-9]|[12]\d|3[01])(?!\d) )
        | (?P<ym>    (?<!\d)(?P<ym_y>\d{4})-(?P<ym_m>0[1-9]|1[0-2])(?!\d) )
        | (?P<named> (?P<mon>[A-Za-z]{3,9})\.?\s*(?P<mon_y>\d{4})(?!\d) )
        | (?P<year>  (?<!\d)(\d{4})(?!\d) )
    """, re.VERBOSE)

    def span(match):
        """(first day, last day) of the period one token stands for, or None."""
        month = None
        if match.group("iso"):
            year = int(match.group("iso_y"))
            month = int(match.group("iso_m"))
            day = int(match.group("iso_d"))
        elif match.group("ym"):
            year, month, day = int(match.group("ym_y")), int(match.group("ym_m")), None
        elif match.group("named"):
            year, day = int(match.group("mon_y")), None
            # not a month name ("from 2020", "Study 1998") -> keep just the year
            month = MONTHS.get(match.group("mon")[:3].lower())
        else:
            year, day = int(match.group("year")), None
        if not 1900 <= year <= 2100:
            return None            # not a year: some other number caught in the text
        if month is None:
            return f"{year}-01-01", f"{year}-12-31"
        if day is None:
            last = days_in_month(year, month)
            return f"{year}-{month:02d}-01", f"{year}-{month:02d}-{last:02d}"
        if day > days_in_month(year, month):
            return None            # e.g. 2023-02-31
        return f"{year}-{month:02d}-{day:02d}", f"{year}-{month:02d}-{day:02d}"

    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return None, None, None
    value = re.sub(r"\s+", " ", str(raw)).strip()
    value = value.replace("–", "-").replace("—", "-").replace("−", "-")
    if value == "" or value.lower() == "nan":
        return None, None, None    # empty cell: nothing to warn about

    decade = re.fullmatch(r"(?:early |mid[ -]|late )?(\d{3}0)'?s", value, re.IGNORECASE)
    if decade:
        first = int(decade.group(1))
        return f"{first}-01-01", f"{first + 9}-12-31", None

    spans = [s for s in (span(m) for m in token_re.finditer(value)) if s]
    if not spans:
        return None, None, "no date found"
    # min/max, not first/last: a cell holding one period per centre
    # ("2007-2021 (UMCG), 2015-2021 (MDACC)") covers all of them.
    return min(s[0] for s in spans), max(s[1] for s in spans), None


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
excel_doc = os.path.join(BASE_DIR, "data", "DB.xlsx")
df = pd.read_excel(excel_doc,sheet_name=0,skiprows=1,header=None)

# Normalise whitespace in every text cell up front: trim the ends and collapse any run
# of spaces/tabs/newlines into a single space. Excel data often carries stray/duplicated
# spaces (e.g. "Gagliardi " vs "Gagliardi", or "Hodgkin  Breast"); if the same value is
# stored in two whitespace shapes, an option can silently vanish from the site's filters
# (see web/assets/js/filter_results.js). Doing it here fixes it at the source for every
# column at once, so it stays clean on each re-import (this script empties + reloads).
df = df.applymap(lambda x: re.sub(r'\s+', ' ', x).strip() if isinstance(x, str) else x)

# A row without an anatomical structure cannot be imported. The structure loop below
# skips it, but every other loop (studiedmodel, treatmentplan, ...) would still insert
# its row and point idStructure at a structure id that was never created -- a foreign
# key violation that aborts the whole import. Drop those rows here, once, before any
# insert: the index is deliberately NOT reset, so every "id = i + 1" below keeps
# matching its original spreadsheet row and the remaining rows stay aligned.
_col_structure = excel_col_to_index('B')
_col_pmid = excel_col_to_index('A')
_no_structure = df[df[_col_structure].isna() | (df[_col_structure].astype(str).str.strip() == "")]
if not _no_structure.empty:
    print(f"\n[STRUCTURE] {len(_no_structure)} row(s) have no structure and were NOT imported:")
    for _i, _row in _no_structure.iterrows():
        _pmid = _row[_col_pmid]
        _pmid = f"PMID {_pmid}" if pd.notna(_pmid) else "no PMID"
        print(f"  - ligne {_i + 1} ({_pmid})")
    print("  Fix these rows in DB.xlsx and re-run to include them.\n")
    df = df.drop(_no_structure.index)

print("Excel file reading completed.")
print("DataFrame dimensions:", df.shape)
print("First rows preview:")
print(df)
# print('bjr')

start_time = time.time(); 

#empty tables
# DELETE FROM, not TRUNCATE: TRUNCATE is DDL, so it commits on the spot and
# cannot be undone -- one failed import would then leave the database empty for
# good. DELETE is ordinary DML and rolls back with the rest of the transaction.
# It does not reset AUTO_INCREMENT the way TRUNCATE did, which is why every
# per-row table below is inserted with an explicit id (= its Excel row).
with db_step() as conn:
    # Désactiver les contraintes FK (session variable, not DDL: safe inside the tx)
    conn.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))

    # Vider toutes les tables
    conn.execute(text("DELETE FROM treatmentplan;"))
    conn.execute(text("DELETE FROM tumor;"))
    conn.execute(text("DELETE FROM ref_tumor;"))
    conn.execute(text("DELETE FROM patientgroup;"))
    conn.execute(text("DELETE FROM dosedistribution;"))
    conn.execute(text("DELETE FROM ref_dosealgorithm;"))
    conn.execute(text("DELETE FROM followup;"))
    conn.execute(text("DELETE FROM ref_exams;"))
    conn.execute(text("DELETE FROM institutioninformation;"))
    conn.execute(text("DELETE FROM ref_modality;"))
    conn.execute(text("DELETE FROM ref_technique;"))
    conn.execute(text("DELETE FROM ref_planningsystem;"))
    conn.execute(text("DELETE FROM prescription;"))
    conn.execute(text("DELETE FROM studiedmodel;"))
    conn.execute(text("DELETE FROM ref_model;"))
    conn.execute(text("DELETE FROM clinicalresponsedata;"))
    conn.execute(text("DELETE FROM ref_endpoint;"))
    conn.execute(text("DELETE FROM ref_structure;"))
    conn.execute(text("DELETE FROM structure;"))
    conn.execute(text("DELETE FROM ref_imaging;"))
    conn.execute(text("DELETE FROM reference_pub;"))

    # Réactiver les contraintes FK
    conn.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))

print('Reset table : succes')

#structure creation 
col_b_index = excel_col_to_index('B') 
unique_structures = df[col_b_index].dropna().unique() #all the unique name of nameStructure

ref_structure = [ 
    {"nameStructure" : str(name).strip(), "type": "OAR", "language": "en_EN" }
    for name in unique_structures
]

#tumor creation 
col_tumor = excel_col_to_index('P')
unique_tumor = df[col_tumor].dropna().unique()
ref_tumor = [
    {"typeTumor" : str(name).strip(), "language": "en_EN"}
    for name in unique_tumor
]

#endpoint creation 
col_nameEndpoint = excel_col_to_index('C')
col_scoreEndpoint = excel_col_to_index('D')
col_scoringCriteria = excel_col_to_index('E')
col_guidelines= excel_col_to_index('F')
col_link = excel_col_to_index('G')

row = df.iloc[0]
unique_endpoint = []
seen = set()
canonical_endpoint_names = {}

for i, row in df.iterrows(): 

    endpoint_tuple = (
        row[col_nameEndpoint], row[col_scoreEndpoint], row[col_scoringCriteria], row[col_guidelines], row[col_link]
    )

    # orthographe canonique du nom : la 1ère rencontrée gagne ("Dry Eye" puis "Dry eye" → "Dry Eye")
    name_val = endpoint_tuple[0]
    if isinstance(name_val, str):
        name_val = canonical_endpoint_names.setdefault(name_val.strip().lower(), name_val.strip())
        endpoint_tuple = (name_val,) + endpoint_tuple[1:]

    # clé insensible à la casse : "Dry eye" et "Dry Eye" = le même endpoint (on garde la 1ère orthographe)
    endpoint_key = tuple(
        v.strip().lower() if isinstance(v, str) else (None if pd.isna(v) else v)
        for v in endpoint_tuple
    )

    if endpoint_key not in seen:
        seen.add(endpoint_key)
        unique_endpoint.append(list(endpoint_tuple))

#studiedModel creation     
col_nameModel = excel_col_to_index('BS')
col_nameEndpoint = excel_col_to_index('C')
col_doseAxis = excel_col_to_index('EF')
col_vEff = excel_col_to_index('EE')
col_method = excel_col_to_index('BX')
col_quid = excel_col_to_index('BY')
col_p = excel_col_to_index('BZ')
col_auc = excel_col_to_index('CA')
col_aic = excel_col_to_index('BW')

col_D50_Value = excel_col_to_index('CB')
col_D50_CI95min = excel_col_to_index('CC')
col_D50_CI95max = excel_col_to_index('CD')
col_D50_CI68min = excel_col_to_index('CE')
col_D50_CI68max = excel_col_to_index('CF')

col_S_Value = excel_col_to_index('CG')
col_S_95min = excel_col_to_index('CH')
col_S_95max = excel_col_to_index('CI')
col_S_CI68min = excel_col_to_index('CJ')
col_S_CI68max = excel_col_to_index('CK')

col_gamma_Value = excel_col_to_index('CL')
col_gamma_95min = excel_col_to_index('CM')
col_gamma_95max = excel_col_to_index('CN')
col_gamma_CI68min = excel_col_to_index('CO')
col_gamma_CI68max = excel_col_to_index('CP')

col_m_Value = excel_col_to_index('CQ')
col_m_95min = excel_col_to_index('CR')
col_m_95max = excel_col_to_index('CS')
col_m_CI68min = excel_col_to_index('CT')
col_m_CI68max = excel_col_to_index('CU')

col_n_Value = excel_col_to_index('CV')
col_n_95min = excel_col_to_index('CW')
col_n_95max = excel_col_to_index('CX')
col_n_CI68min = excel_col_to_index('CY')
col_n_CI68max = excel_col_to_index('CZ')

col_k_Value = excel_col_to_index('DA')
col_k_95min = excel_col_to_index('DB')
col_k_95max = excel_col_to_index('DC')
col_k_CI68min = excel_col_to_index('DD')
col_k_CI68max = excel_col_to_index('DE')



#insert Ref_Endpoint
# Explicit ids here too (= position in the unique list). AUTO_INCREMENT is no
# longer reset by the reset step, so leaving these to the counter would push
# every reference id further up on each re-import.
with db_step() as conn:
    for ref_n, endpoint in enumerate(unique_endpoint, start=1):
        params = {
            "idEndpoint": ref_n,
            "idExams": 1,
            "name": endpoint[0],
            "tissue": "",
            "severity": endpoint[1],
            "scoring": endpoint[2],
            "guidelines": endpoint[3],
            "link": endpoint[4],
            "language": "en_EN"
        }

         # Remplacer les float nan par None pour éviter l'erreur MySQL
        for key, value in params.items():
            if isinstance(value, float) and math.isnan(value):
                params[key] = None 

        conn.execute(
            text("""
                INSERT INTO ref_endpoint (idEndpoint, idExams, nameEndpoint, tissue, severity, scoringCriteria, guidelines, linkToEndpoint, language)
                VALUES (:idEndpoint, :idExams, :name, :tissue, :severity, :scoring, :guidelines, :link, :language)
            """), 
            params
        )


# insert Ref_Structure and Ref_tumor
with db_step() as conn:
    for ref_n, ref in enumerate(ref_structure, start=1):
        conn.execute(text("""
            INSERT INTO ref_structure (idRefStructure, nameStructure, type, language)
            VALUES (:idRefStructure, :nameStructure, :type, :language)
        """), {**ref, "idRefStructure": ref_n})

    for ref_n, refT in enumerate(ref_tumor, start=1):
        conn.execute(text("""
            INSERT INTO ref_tumor (idRefTumor, typeTumor, language)
            VALUES (:idRefTumor, :typeTumor, :language)
        """), {**refT, "idRefTumor": ref_n})

#insert Ref_Model : construit uniquement à partir des noms de modèles réellement
#présents dans l'Excel, la table (et donc le site) reste alignée avec les données.

# groupes de colonnes Excel (valeur, IC95min, IC95max, IC68min, IC68max) par paramètre
PARAM_COLS = {
    "D50": (col_D50_Value, col_D50_CI95min, col_D50_CI95max, col_D50_CI68min, col_D50_CI68max),
    "s":   (col_S_Value, col_S_95min, col_S_95max, col_S_CI68min, col_S_CI68max),
    "g":   (col_gamma_Value, col_gamma_95min, col_gamma_95max, col_gamma_CI68min, col_gamma_CI68max),
    "m":   (col_m_Value, col_m_95min, col_m_95max, col_m_CI68min, col_m_CI68max),
    "n":   (col_n_Value, col_n_95min, col_n_95max, col_n_CI68min, col_n_CI68max),
    "k":   (col_k_Value, col_k_95min, col_k_95max, col_k_CI68min, col_k_CI68max),
}

REF_LYMAN = ("Lyman, 1985", "https://pubmed.ncbi.nlm.nih.gov/3867079/")
# paramètres (nom, unité) et référence de chaque modèle connu, indexés par nom en
# minuscules ; le nom du paramètre renvoie à son groupe de colonnes dans PARAM_COLS.
# Un modèle de l'Excel absent d'ici est quand même inséré (sans paramètres) avec un
# avertissement : il suffit alors d'ajouter sa définition ci-dessous.
MODEL_DEFS = {
    "poisson":         {"params": [("D50", "Gy"), ("g", "noUnity")], "reference": None},
    "karlsson–lax":    {"params": [("D50", "Gy"), ("g", "noUnity")], "reference": None},
    "seriality":       {"params": [("D50", "Gy"), ("s", "noUnity"), ("g", "noUnity")], "reference": None},
    "lkb":             {"params": [("D50", "Gy"), ("m", "noUnity"), ("n", "noUnity")], "reference": None},
    "glkb":            {"params": [("D50", "Gy"), ("m", "noUnity"), ("n", "noUnity")], "reference": None},
    "lyman":           {"params": [("D50", "Gy"), ("m", "noUnity"), ("n", "noUnity")], "reference": REF_LYMAN},
    "critical volume": {"params": [("D50", "Gy"), ("g", "noUnity")], "reference": None},
    "leud":            {"params": [("D50", "Gy"), ("m", "noUnity"), ("n", "noUnity")], "reference": None},
    "logit eud":       {"params": [("D50", "Gy"), ("n", "noUnity"), ("k", "noUnity")], "reference": None},
    "logit-eud":       {"params": [("D50", "Gy"), ("n", "noUnity"), ("k", "noUnity")], "reference": None},
    "logistic":        {"params": [("D50", "Gy"), ("k", "noUnity")], "reference": None},
    "log-logistic":    {"params": [("D50", "Gy"), ("g", "noUnity")], "reference": None},
    "log logistic":    {"params": [("D50", "Gy"), ("g", "noUnity")], "reference": None},
    "probit":          {"params": [("D50", "Gy"), ("g", "noUnity")], "reference": None},
    "parallel fsu":    {"params": [("D50", "Gy"), ("m", "noUnity"), ("k", "noUnity")], "reference": None},
    "dose threshold":  {"params": [("D50", "Gy"), ("m", "noUnity")], "reference": None},
    "dose treshold":   {"params": [("D50", "Gy"), ("m", "noUnity")], "reference": None},
    "mean dose":       {"params": [("D50", "Gy"), ("m", "noUnity"), ("n", "noUnity")], "reference": None},
    "logit":           {"params": [("D50", "Gy"), ("n", "noUnity"), ("k", "noUnity")], "reference": None},
    "no model":        {"params": [], "reference": None},
}

# première orthographe rencontrée = orthographe canonique (comme pour les endpoints)
canonical_model_names = {}
model_names = []
for value in df[col_nameModel].dropna():
    name = str(value).strip()
    if name and name.lower() not in canonical_model_names:
        canonical_model_names[name.lower()] = name
        model_names.append(name)

with db_step() as conn:
    for ref_n, name in enumerate(model_names, start=1):
        model_def = MODEL_DEFS.get(name.lower())
        if model_def is None:
            print(f"nameModel '{name}' absent de MODEL_DEFS : inséré sans paramètres (définition à ajouter dans MODEL_DEFS)")
        fields = {"idRefModel": ref_n, "nameModel": name, "nameReference": None,
                  "linkReference": None, "language": "en_EN"}
        for slot in range(1, 6):
            fields[f"parameter{slot}Name"] = None
            fields[f"parameter{slot}Unit"] = "noUnity"
        if model_def is not None:
            for slot, (param_name, param_unit) in enumerate(model_def["params"], start=1):
                fields[f"parameter{slot}Name"] = param_name
                fields[f"parameter{slot}Unit"] = param_unit
            if model_def["reference"] is not None:
                fields["nameReference"], fields["linkReference"] = model_def["reference"]
        conn.execute(text("""
            INSERT INTO ref_model (idRefModel, nameModel, parameter1Name, parameter1Unit, parameter2Name, parameter2Unit,
                parameter3Name, parameter3Unit, parameter4Name, parameter4Unit, parameter5Name, parameter5Unit,
                nameReference, linkReference, language)
            VALUES (:idRefModel, :nameModel, :parameter1Name, :parameter1Unit, :parameter2Name, :parameter2Unit,
                :parameter3Name, :parameter3Unit, :parameter4Name, :parameter4Unit, :parameter5Name, :parameter5Unit,
                :nameReference, :linkReference, :language)
        """), fields)
row = df.iloc[0]

col_name_structure = excel_col_to_index('B')   # cstructure name
col_type_structure = excel_col_to_index('O')   # type (OAR / Target)
col_outline = excel_col_to_index('BT')         # outline description
col_slice1 = excel_col_to_index('AL')          # sliceThickness1

#insert Ref_Structure and Structure 
# ids of the structure rows actually created, so the studiedmodel loop below can tell
# a real structure from one that was skipped instead of pointing at a missing id.
structure_ids = set()
with db_step() as conn: 
    for i, row in df.iterrows(): 
        name_structure = row[col_name_structure]

        if pd.isna(name_structure): 
            continue
        
        id_ref = conn.execute(text( """ 
            SELECT idRefStructure FROM ref_structure WHERE nameStructure = :name"""), {"name": name_structure}) .fetchone()

        if id_ref is not None: 
            id_ref_structure = id_ref[0]

            
        id_ref = conn.execute(text("""
                SELECT idRefStructure FROM ref_structure WHERE nameStructure = :name
            """), {"name": row[excel_col_to_index('B')]}).fetchone()

        if id_ref is None:
            print(f"Ligne {i+1} ignored (structure '{name_structure}' no found)")
            continue 


        type_structure = safe_none(row[col_type_structure])
        if type_structure is not None:
            type_structure = str(type_structure).strip()
            if type_structure not in ('OAR', 'Target'):
                print(f"Ligne {i+1}: type '{type_structure}' unknown (expected OAR or Target) → type NULL")
                type_structure = None

        # explicit id = Excel row: see the note on the reset above. It keeps
        # studiedmodel's positional link (idStructure = idStudiedModel) exact even
        # when a row above was skipped, and keeps ids stable across re-imports.
        conn.execute(text("""INSERT INTO structure (idStructure, idRefStructure, type, outlineDescription, sliceThickness1_Mm, sliceThickness2_Mm)
                VALUES (:idStructure, :idRefStructure, :type, :outlineDescription, :sliceThickness1, :sliceThickness2)
            """), {
                "idStructure": i + 1,
                "idRefStructure": id_ref[0],
                "type": type_structure,
                "outlineDescription": row[col_outline] if pd.notna(row[col_outline]) else None,
                "sliceThickness1": safe_float(row[col_slice1]),
                "sliceThickness2": None
            } )
        structure_ids.add(i + 1)


#insert Reference 
col_nameAuthor = excel_col_to_index('EI')
col_title = excel_col_to_index('EJ')
col_publication = excel_col_to_index('EK')
col_year = excel_col_to_index('EL')
col_othersInfo = excel_col_to_index('EM')
col_doi = excel_col_to_index('EN')
col_url = excel_col_to_index('EO')

with db_step() as conn: 

    for i, row in df.iterrows(): 
        nameAuthor = safe_none(row[col_nameAuthor])
        title = safe_none(row[col_title])
        publication = safe_none(row[col_publication])
        otherInfo = safe_none(row[col_othersInfo]) 
        date_raw = safe_none(row[col_year])
        doi = safe_none(row[col_doi])
        url = safe_none(row[col_url])

        if date_raw is None: 
            year = None 
        else : 
            date_int = int(date_raw)
            # print("the year is", date_int)
            # year = f"{date_int}-01-01"
            year = date_int

        conn.execute(text( """ INSERT INTO reference_pub
        (idReference,
        nameAuthor,
        title,
        publication,
        year,
        othersInfo, doi, url)
        VALUES (:idReference, :nameAuthor, :title, :publication, :year, :othersInfo, :doi, :url)"""),
        {
            "idReference": i + 1,   # explicit id = Excel row (studiedmodel links by position)
            "nameAuthor": nameAuthor,
            "title": title,
            "publication": publication,
            "year": year, 
            "othersInfo": otherInfo,
            "doi": doi, 
            "url": url
        })

#insert StudiedModel
# remember each row's studiedmodel id so the treatment plan inserted for the SAME Excel row
# (below) can store an explicit link back to it (treatmentplan.idStudiedModel)
studiedmodel_ids = {}
with db_step() as conn:
    for i, row in df.iterrows():
        name_model = row[col_nameModel]
        if isinstance(name_model, str):
            # retrouve l'orthographe canonique insérée dans ref_model (espaces/casse près)
            name_model = canonical_model_names.get(name_model.strip().lower(), name_model.strip())
        name_endpoint = row[col_nameEndpoint]
        if isinstance(name_endpoint, str):
            name_endpoint = name_endpoint.strip()

        if pd.isna(name_model) or name_model == "":
            print(f"Ligne {i+1}: nameModel missing → insertion with fields NULL")
            id_ref_value = None
        else:
            id_ref = conn.execute(text(""" SELECT idRefModel FROM ref_model WHERE nameModel = :name """),
            {"name": name_model}).fetchone()
            if id_ref is None:
                print(f"Ligne {i+1} avec nameModel '{name_model}' non trouvé : insertion avec champs NULL")
                id_ref_value = None
            else:
                id_ref_value = id_ref[0]

        if pd.isna(name_endpoint):
            print(f"Ligne {i+1}: nameEndpoint missing → insertion with field NULL")
            id_ref_endpoint = None
        else:
            id_endpoint = conn.execute(text("""
                SELECT idEndpoint FROM ref_endpoint WHERE nameEndpoint = :nameEndpoint
            """), {"nameEndpoint": name_endpoint}).fetchone()
            if id_endpoint is None:
                print(f"Line {i+1} with nameEndpoint '{name_endpoint}' not found : insertion with fields NULL")
                id_ref_endpoint = None
            else:
                id_ref_endpoint = id_endpoint[0]

        # valeurs des paramètres : lues d'après la définition du modèle (MODEL_DEFS),
        # chaque slot pointant vers son groupe de colonnes Excel (PARAM_COLS)
        param_fields = {}
        for slot in range(1, 6):
            for suffix in ("Value", "ConfInterval95min", "ConfInterval95max",
                           "ConfInterval68min", "ConfInterval68max", "StandardDeviation"):
                param_fields[f"parameter{slot}{suffix}"] = None

        model_def = MODEL_DEFS.get(name_model.lower()) if isinstance(name_model, str) else None
        if id_ref_value is not None and id_ref_endpoint is not None and model_def is not None:
            for slot, (param_name, _param_unit) in enumerate(model_def["params"], start=1):
                col_value, col_95min, col_95max, col_68min, col_68max = PARAM_COLS[param_name]
                v95min, v95max = split_range(row[col_95min], row[col_95max])
                v68min, v68max = split_range(row[col_68min], row[col_68max])
                param_fields[f"parameter{slot}Value"] = safe_float(row[col_value])
                param_fields[f"parameter{slot}ConfInterval95min"] = safe_float(v95min)
                param_fields[f"parameter{slot}ConfInterval95max"] = safe_float(v95max)
                param_fields[f"parameter{slot}ConfInterval68min"] = safe_float(v68min)
                param_fields[f"parameter{slot}ConfInterval68max"] = safe_float(v68max)

        result = conn.execute(text("""INSERT INTO studiedmodel (idStudiedModel, idRefModel, idEndpoint, doseAxis, vEff, method, quid, p, aic, auc, parameter1Value,parameter1ConfInterval95min,parameter1ConfInterval95max,parameter1ConfInterval68min,parameter1ConfInterval68max,parameter1StandardDeviation,
                    parameter2Value, parameter2ConfInterval95min,parameter2ConfInterval95max,parameter2ConfInterval68min, parameter2ConfInterval68max,parameter2StandardDeviation,
                    parameter3Value,parameter3ConfInterval95min,parameter3ConfInterval95max,parameter3ConfInterval68min, parameter3ConfInterval68max,parameter3StandardDeviation,
                    parameter4Value,parameter4ConfInterval95min,parameter4ConfInterval95max,parameter4ConfInterval68min, parameter4ConfInterval68max,parameter4StandardDeviation,
                    parameter5Value,parameter5ConfInterval95min,parameter5ConfInterval95max,parameter5ConfInterval68min, parameter5ConfInterval68max,parameter5StandardDeviation)

                    VALUES (:idStudiedModel, :idRefModel, :idEndpoint, :doseAxis, :vEff, :method, :quid, :p, :aic, :auc,

                    :parameter1Value, :parameter1ConfInterval95min, :parameter1ConfInterval95max,
                    :parameter1ConfInterval68min, :parameter1ConfInterval68max, :parameter1StandardDeviation,

                    :parameter2Value, :parameter2ConfInterval95min, :parameter2ConfInterval95max,
                    :parameter2ConfInterval68min, :parameter2ConfInterval68max, :parameter2StandardDeviation,

                    :parameter3Value, :parameter3ConfInterval95min, :parameter3ConfInterval95max,
                    :parameter3ConfInterval68min, :parameter3ConfInterval68max, :parameter3StandardDeviation,

                    :parameter4Value, :parameter4ConfInterval95min, :parameter4ConfInterval95max,
                    :parameter4ConfInterval68min, :parameter4ConfInterval68max, :parameter4StandardDeviation,

                    :parameter5Value, :parameter5ConfInterval95min, :parameter5ConfInterval95max,
                    :parameter5ConfInterval68min, :parameter5ConfInterval68max, :parameter5StandardDeviation
                    )
                        """), {
                                "idStudiedModel": i + 1,   # explicit id = Excel row
                                "idRefModel": id_ref_value,
                                "idEndpoint": id_ref_endpoint,
                                "doseAxis": safe_none(row[col_doseAxis]),
                                "vEff": safe_none(row[col_vEff]),
                                "method": safe_none(row[col_method]),
                                "quid": safe_float(row[col_quid]),
                                "p": safe_float(row[col_p]),
                                "auc": safe_none(row[col_auc]),
                                "aic": safe_none(row[col_aic]),
                                **param_fields
                            } )
        last_inserted_id = i + 1   # the id we just inserted, not lastrowid: DELETE
                                   # does not reset AUTO_INCREMENT, so the counter
                                   # no longer restarts at 1 on a re-import
        studiedmodel_ids[i] = last_inserted_id  # linked from the treatment plan of this row
        # print("les id sont", last_inserted_id)
        # Maintenant, faire un update pour mettre idStructure = idStudiedModel
        # blank-structure rows are dropped before any insert (see the filter after the
        # Excel read), so this normally always holds; if the structure loop skipped the
        # row for any other reason, leave the link NULL rather than emit a dangling id.
        id_structure = last_inserted_id if last_inserted_id in structure_ids else None
        if id_structure is None:
            print(f"Ligne {i+1}: no structure row -> studiedmodel.idStructure left NULL")
        conn.execute(text("""
                UPDATE studiedmodel SET idStructure = :idStruct WHERE idStudiedModel = :idStudied
        """), {"idStruct": id_structure, "idStudied": last_inserted_id})

        #reference 
        conn.execute(text("""
                UPDATE studiedmodel SET idReference = :idReference WHERE idStudiedModel = :idStudied
        """), {"idReference": last_inserted_id, "idStudied": last_inserted_id})
       

#insert tumor 
col_tumor1 = excel_col_to_index('P')
col_location = excel_col_to_index('P')
col_subLocation = excel_col_to_index('Q')
col_stageTumorTNM = excel_col_to_index('T')
col_cancerStageAJCC = excel_col_to_index('S')
col_histologicFinding = excel_col_to_index('R')
with db_step() as conn:
    for i, row in df.iterrows(): 

        tumor = safe_none(row[col_tumor1])
        idRefTumor = conn.execute(text( """ 
            SELECT idRefTumor FROM ref_tumor WHERE typeTumor = :name"""), {"name": tumor}).fetchone()

        if idRefTumor is not None: 
            id_ref_tumor = idRefTumor[0]
        
        else: 
            id_ref_tumor = None

        location = safe_none(row[col_location])
        sublocation = safe_none(row[col_subLocation])
        stageTumorTNM = safe_none(row[col_stageTumorTNM])
        cancerStageAJCC = safe_none(row[col_cancerStageAJCC])
        gtvVolume_cm3 = None, #TODO
        ctvVolume_cm3 = None, #TODO
        ptvVolume_cm3 = None, #TODO
        histologicFinding = safe_none(row[col_histologicFinding])

        conn.execute(text(""" 
        INSERT INTO tumor (
            idTumor,
            idRefTumor,
            location,
            subLocation, 
            stageTumorTNM, 
            cancerStageAJCC, 
            gtvVolume_cm3, 
            ctvVolume_cm3, 
            ptvVolume_cm3, 
            histologicFinding
        ) 
        VALUES (
            :idTumor,
            :idRefTumor,
            :location,
            :subLocation, 
            :stageTumorTNM, 
            :cancerStageAJCC, 
            :gtvVolume_cm3, 
            :ctvVolume_cm3, 
            :ptvVolume_cm3, 
            :histologicFinding
        )
    """), {
        "idTumor": i + 1,   # explicit id = Excel row
        "idRefTumor": id_ref_tumor,
        "location": location,
        "subLocation": sublocation,
        "stageTumorTNM": stageTumorTNM,
        "cancerStageAJCC": cancerStageAJCC,
        "gtvVolume_cm3": gtvVolume_cm3,
        "ctvVolume_cm3": ctvVolume_cm3,
        "ptvVolume_cm3": ptvVolume_cm3,
        "histologicFinding": histologicFinding,
    })




#insert InstitutionInformation 
col_nameInstitute = excel_col_to_index('BP')
col_date = excel_col_to_index('BQ')
with db_step() as conn: 
    for i, row in df.iterrows(): 
        institute_name = row[col_nameInstitute]

        country = extract_country(institute_name)

        start_date, end_date, date_problem = parse_institution_period(row[col_date])
        if date_problem:
            raw_date = str(row[col_date]).strip()
            print(f"Line {i+1} : {date_problem} → '{raw_date}' → insertion with NULL")


        conn.execute(text( """ INSERT INTO institutioninformation
        (idInstitutionInformation,
        nameInstitution,
        department,
        country,
        startDate,
        endDate)
        VALUES (:idInstitutionInformation, :nameInstitution, :department, :country, :startDate, :endDate)"""),
        {
            "idInstitutionInformation": i + 1,   # explicit id = Excel row
            "nameInstitution": safe_none(institute_name),
            "department": "Radiation Therapy", #todo : to update if the databse updates
            "country": country,
            "startDate": start_date, 
            "endDate": end_date,
        })


#insert Ref_DoseAlgorithm 
with db_step() as conn:
    name_algo = ['collapsedCone','pencilBeams','AAA', None]

    for ref_n, algo in enumerate(name_algo, start=1):
        conn.execute(text("""INSERT INTO ref_dosealgorithm
            (idRefDoseAlgorithm,
            nameAlgorithm,
            language)
        VALUES (:idRefDoseAlgorithm, :nameAlgorithm, :language)"""),
        {
            "idRefDoseAlgorithm": ref_n,
            "nameAlgorithm": algo,
            "language": "en_EN",
        })

#insert Dose_distribution 
col_nameAlgorithm = excel_col_to_index('AX')
col_alphaBetaTreatmentConversion_Gy = excel_col_to_index("BV")
col_heterogeneityCorrection = excel_col_to_index('AZ')
col_calculationgrid = excel_col_to_index('AY')

with db_step() as conn: 
    for i, row in df.iterrows(): 
        name_algo = map_algorithm(row[col_nameAlgorithm]) 
        alphabeta = row[col_alphaBetaTreatmentConversion_Gy]
        heterogeneityCorrection = row[col_heterogeneityCorrection]
        calculationgrid = row[col_calculationgrid]
        if safe_none(alphabeta) != None : 
            physicalToBiological = True 
            referenceFraction_Gy = 2 
        else: 
            physicalToBiological = False 
            referenceFraction_Gy = None 

        if name_algo is None: 
            id_refAlgo = conn.execute(text ( """ SELECT idRefDoseAlgorithm FROM ref_dosealgorithm WHERE nameAlgorithm IS NULL  """), {
                "name_algo": name_algo
            }).fetchone()
        
        else: 
            id_refAlgo = conn.execute(text ( """ SELECT idRefDoseAlgorithm FROM ref_dosealgorithm WHERE nameAlgorithm = :name_algo  """), {
                "name_algo": name_algo
            }).fetchone()

        if id_refAlgo:
            id_refAlgo_value = id_refAlgo[0]
            conn.execute(text ( """ INSERT INTO dosedistribution
                (idDoseDistribution, idRefDoseAlgorithm, physicalToBiological, referenceFraction_Gy, alphaBetaTreatmentConversion_Gy, heterogeneityCorrection, calculationGrid_mm3)
                VALUES (:idDoseDistribution, :idRefDoseAlgorithm, :physicalToBiological, :referenceFraction_Gy, :alphaBetaTreatmentConversion_Gy, :heterogeneityCorrection, :calculationGrid_mm3)
                """), {
                    "idDoseDistribution": i + 1,   # explicit id = Excel row (this insert is
                                                   # conditional, so a skipped row leaves a
                                                   # gap instead of shifting every id after it)
                    "idRefDoseAlgorithm": id_refAlgo_value,
                    "physicalToBiological" : physicalToBiological,
                    "referenceFraction_Gy" : referenceFraction_Gy,
                    "alphaBetaTreatmentConversion_Gy" : safe_float(alphabeta),
                    "heterogeneityCorrection" : safe_boolean(heterogeneityCorrection),
                    "calculationGrid_mm3" : safe_float(calculationgrid),
                })
        else:
            print(f"Line {i+1} Algo {name_algo} not found in Ref_DoseAlgorithm")

                 
#insert patient 
col_numberpatient = excel_col_to_index('H')
col_fractionMale= excel_col_to_index('I')
col_fractionFemale = excel_col_to_index('J')
col_ageMean = excel_col_to_index('K')
col_ageRange = excel_col_to_index('L')
col_karnofskyScore = excel_col_to_index('N')
col_clinicalHistory = excel_col_to_index('M')

with db_step() as conn: 
    for i, row in df.iterrows(): 
        numberpatient = safe_float(row[col_numberpatient])
        print(f"ligne {i+1} number patient is ", numberpatient)
        fractionMale = safe_float(row[col_fractionMale])
        fractionFemale = safe_float(row[col_fractionFemale])
        ageMean = safe_float(row[col_ageMean])
        age_parser = parse_age_range(row[col_ageRange])
        ageRangeMin = safe_float(age_parser[0])
        ageRangeMax = safe_float(age_parser[1])
        karnofskyScore = safe_float(row[col_karnofskyScore])
        clinicalHistory = safe_none(row[col_clinicalHistory])

        conn.execute(text ( """ INSERT INTO patientgroup
                (idPatientGroup, numberPopulation, fractionFemale, fractionMale, ageMean, ageRangeMin, ageRangeMax, otherTreatments, chemotherapy, karnofskyScore_percentage, clinicalHistory, comments)
                VALUES (:idPatientGroup, :numberPopulation, :fractionFemale, :fractionMale, :ageMean, :ageRangeMin, :ageRangeMax, :otherTreatments, :chemotherapy, :karnofskyScore_percentage, :clinicalHistory, :comments)
                """), {
                    "idPatientGroup": i + 1,   # explicit id = Excel row
                    "numberPopulation": numberpatient,
                    "fractionFemale" : fractionFemale,
                    "fractionMale" : fractionMale,
                    "ageMean" : ageMean,
                    "ageRangeMin" : ageRangeMin,
                    "ageRangeMax" : ageRangeMax,
                    "otherTreatments": None,
                    "chemotherapy": None ,
                    "karnofskyScore_percentage": karnofskyScore , 
                    "clinicalHistory": clinicalHistory, 
                    "comments": None,
                })


#insert Prescription 
col_volume = excel_col_to_index('AB')
col_meanTotalDose =  excel_col_to_index('AD')
col_totalDoseRange=  excel_col_to_index('AE')
col_fractionPerWeek = excel_col_to_index('AG')
col_numberFractionPerDay = excel_col_to_index('AH')
col_dosePerFraction = excel_col_to_index('AF')
col_overallTreatmentTime = excel_col_to_index('AI')

with db_step() as conn:
    for i, row in df.iterrows(): 
        volume = safe_none(row[col_volume])
        meanTotalDose = safe_none(row[col_meanTotalDose])
        totalDoseRange = safe_none(row[col_totalDoseRange])
        totalDoseSD = None
        fractionPerWeek = safe_float(row[col_fractionPerWeek])
        numberFractionPerDay = safe_float(row[col_numberFractionPerDay])
        dosePerFraction = safe_float(row[col_dosePerFraction])
        overallTreatmentTime = safe_float(row[col_overallTreatmentTime]) 
        comments = None 

        if(isinstance(meanTotalDose, (float, int))): 
            meanTotalDose_number = meanTotalDose
            meanTotalDose_string = None 
        elif isinstance(meanTotalDose, str): 
            meanTotalDose_number = None 
            meanTotalDose_string = meanTotalDose
        else: 
            meanTotalDose_number = None
            meanTotalDose_string = None 

        conn.execute(text("""
            INSERT INTO prescription (
                idPrescription,
                volume,
                meanTotalDose_Gy, 
                meanTotalDose_String, 
                totalDoseRange, 
                totalDoseStandardDeviation, 
                fractionPerWeek, 
                numberFractionPerDay, 
                dosePerFraction, 
                overallTreatmentTime, 
                comments
            ) VALUES (
                :idPrescription,
                :volume,
                :meanTotalDose_Gy,
                :meanTotalDose_String, 
                :totalDoseRange, 
                :totalDoseStandardDeviation, 
                :fractionPerWeek, 
                :numberFractionPerDay, 
                :dosePerFraction, 
                :overallTreatmentTime, 
                :comments
            )
            """), {
                "idPrescription": i + 1,   # explicit id = Excel row
                "volume": volume,
                "meanTotalDose_Gy": meanTotalDose_number,
                "meanTotalDose_String": meanTotalDose_string,
                "totalDoseRange": totalDoseRange,
                "totalDoseStandardDeviation": totalDoseSD,
                "fractionPerWeek": fractionPerWeek,
                "numberFractionPerDay": numberFractionPerDay,
                "dosePerFraction": dosePerFraction,
                "overallTreatmentTime": overallTreatmentTime,
                "comments": comments
            })
            

#insert followUp

col_duration = excel_col_to_index('U')
col_periodicity = excel_col_to_index('V')
col_objectif = excel_col_to_index('W')
col_subjectif = excel_col_to_index('X')
col_comments = excel_col_to_index('Y')
col_time_model = excel_col_to_index('Z')
col_endpoint_description = excel_col_to_index('E')

with db_step() as conn: 
    for i, row in df.iterrows(): 
        duration = safe_float(row[col_duration])
        periodicity = safe_none(row[col_periodicity])
        objectif = safe_none(row[col_objectif])
        subjectif = safe_none(row[col_subjectif])
        time_model = safe_none(row[col_time_model])
        comments = safe_none(row[col_comments])
        endpoint_description = safe_none(row[col_endpoint_description])

        conn.execute(text("""
            INSERT INTO followup (
                idFollowUp,
                idRefExams,
                duration_Year,
                periodicity,
                objectiveAssessment,
                subjectiveAssessment,
                timeModelEndpoint,
                endpointDescription,
                comments
            ) VALUES (
                :idFollowUp,
                :idRefExams,
                :duration_Year,
                :periodicity, 
                :objectiveAssessment, 
                :subjectiveAssessment, 
                :timeModelEndpoint, 
                :endpointDescription,
                :comments
            )
            """), {
                "idFollowUp": i + 1,   # explicit id = Excel row
                "idRefExams": None,
                "duration_Year": duration,
                "periodicity": periodicity,
                "objectiveAssessment": objectif,
                "subjectiveAssessment": subjectif,
                "timeModelEndpoint": time_model,
                "endpointDescription": endpoint_description, 
                "comments": comments
            })




#insert Ref_Modality
col_modality = excel_col_to_index('BJ')

modality_enum = ('60Co', '137Cs', '192Ir', '135I', 'X-Rays', 'Electrons', 'Protons', 'Carbon ions', 'Photons', 'Photons Electrons')
modality_ids = {}

with db_step() as conn:
    ref_n = 0
    for value in df[col_modality].dropna().unique():
        value = str(value).strip()
        if value not in modality_enum:
            print(f"Modality '{value}' not in ref_modality enum → rows with this value get idRefModality NULL")
            continue
        ref_n += 1   # counted only for the values actually inserted
        conn.execute(text("""
            INSERT INTO ref_modality (idRefModality, modality, language)
            VALUES (:idRefModality, :modality, :language)
        """), {"idRefModality": ref_n, "modality": value, "language": "en_EN"})
        modality_ids[value] = ref_n

#insert TreatmentPlan
col_immobilizationSystem = excel_col_to_index('BH')
col_energy = excel_col_to_index('AT')
col_field_String = excel_col_to_index('AS')
col_nameEndpoint1= excel_col_to_index('C')

with db_step() as conn:
    for i, row in df.iterrows():

        immobilizationSystem = safe_none(row[col_immobilizationSystem])
        energy_raw = safe_none(row[col_energy])
        field = safe_none(row[col_field_String])

        modality_raw = safe_none(row[col_modality])
        if modality_raw is None:
            id_ref_modality = None
        else:
            id_ref_modality = modality_ids.get(str(modality_raw).strip())
        beamGantryDirection = None #TODO to fill once the databse is updated 
        beamCollimatorDirection = None #TODO to fill once the databse is updated 
        couchDirection = None #TODO to fill once the databse is updated 
        accessories_String = None #TODO to fill once the databse is updated 
        treatmentUnit = None #TODO to fill once the databse is updated 
        versionTPS = None #TODO to fill once the databse is updated 

        if isinstance(energy_raw, (float, int)): 
            energy_float = energy_raw 
            energy_string = None
        elif isinstance(energy_raw, str): 
            energy_string = energy_raw 
            energy_float = None
        else: 
            energy_string = None 
            energy_float = None

        if pd.isna(row[col_nameEndpoint1]): 
            print(f"Ligne {i+1}: nameEndpoint missing → insertion with field NULL")
            name_endpoint = None 
        else:
            name_endpoint = row[col_nameEndpoint1]
            if isinstance(name_endpoint, str):
                name_endpoint = name_endpoint.strip()

        id_end = conn.execute(text(""" SELECT idEndpoint FROM ref_endpoint WHERE nameEndpoint = :name """), {"name": name_endpoint}).fetchone()
        
        if id_end is not None: 
            id_endpoint = id_end[0]
        
        else: 
            id_endpoint = None

        result = conn.execute(text(""" 
            INSERT INTO treatmentplan (
                idTreatmentPlan,
                idEndpoint,
                idStudiedModel,
                idRefModality,
                immobilizationSystem,
                beamGantryDirection,
                beamCollimatorDirection,
                couchDirection,
                accessories_String,
                treatmentUnit,
                energy,
                energy_String,
                field_String,
                versionTPS
            )
            VALUES (
                :idTreatmentPlan,
                :idEndpoint,
                :idStudiedModel,
                :idRefModality,
                :immobilizationSystem,
                :beamGantryDirection,
                :beamCollimatorDirection,
                :couchDirection,
                :accessories_String,
                :treatmentUnit,
                :energy,
                :energy_String,
                :field_String,
                :versionTPS
            )
        """), {
            "idTreatmentPlan": i + 1,   # explicit id = Excel row
            "idEndpoint" : id_endpoint,
            "idStudiedModel": studiedmodel_ids.get(i),  # explicit 1:1 link to this row's model
            "idRefModality": id_ref_modality,
            "immobilizationSystem": immobilizationSystem,
            "beamGantryDirection": beamGantryDirection,
            "beamCollimatorDirection": beamCollimatorDirection,
            "couchDirection": couchDirection,
            "accessories_String": accessories_String,
            "treatmentUnit": treatmentUnit,
            "energy": energy_float,
            "energy_String": energy_string,
            "field_String": field,
            "versionTPS": versionTPS,
        })

        last_inserted_id = i + 1   # the id we just inserted (see the studiedmodel note)

        # Patient Group
        conn.execute(text("""
                UPDATE treatmentplan SET idPatientGroup = :idPatient WHERE idTreatmentPlan = :idTreatment
        """), {"idPatient": last_inserted_id, "idTreatment": last_inserted_id})

        #dosedistribution 
        conn.execute(text("""
                UPDATE treatmentplan SET idDoseDistribution = :idDose WHERE idTreatmentPlan = :idTreatment
        """), {"idDose": last_inserted_id, "idTreatment": last_inserted_id})

        #tumor 
        conn.execute(text("""
                UPDATE treatmentplan SET idTumor = :idTumor WHERE idTreatmentPlan = :idTreatment
        """), {"idTumor": last_inserted_id, "idTreatment": last_inserted_id})

        #institution 
        conn.execute(text("""
                UPDATE treatmentplan SET idInstitutionInformation = :idInstitutionInformation WHERE idTreatmentPlan = :idTreatment
        """), {"idInstitutionInformation": last_inserted_id, "idTreatment": last_inserted_id})

        #prescription 
        conn.execute(text("""
                UPDATE treatmentplan SET idPrescription = :idPrescription WHERE idTreatmentPlan = :idTreatment
        """), {"idPrescription": last_inserted_id, "idTreatment": last_inserted_id})
       
        #followUp 
        conn.execute(text("""
                UPDATE treatmentplan SET idFollowUp = :idFollowUp WHERE idTreatmentPlan = :idTreatment
        """), {"idFollowUp": last_inserted_id, "idTreatment": last_inserted_id})

       


end_time = time.time()

with db_step() as conn:
    df_result = pd.read_sql("SELECT * FROM studiedmodel", conn)
    print(df_result)

# Everything above ran in one uncommitted transaction. This is the point of no
# return: reaching it means every table was refilled without error. Any failure
# before it leaves the transaction open, and the atexit hook rolls it back, so
# the database keeps the contents it had when the script started.
_tx.commit()
_conn.close()
print("Import committed.")

# with db_step() as conn:
#     df_result = pd.read_sql("SELECT * FROM Structure ", conn)
#     print(df_result)

# with db_step() as conn:
#     df_result = pd.read_sql("SELECT idStudiedModel, idRefModel, parameter1Value,  parameter2Value, parameter3Value, parameter4Value, parameter5Value FROM StudiedModel ", conn)
#     print(df_result)


print(f"Time to insert in the database : {end_time - start_time:.2f} secondes")
