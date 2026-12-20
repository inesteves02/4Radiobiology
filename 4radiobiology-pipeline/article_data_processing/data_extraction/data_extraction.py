"""
RT Extractor — Open Source Edition (v7)
Two-pass extraction. Fixes all diagnosed Mistral 7B failure modes:
  - No invented time points
  - Correct parameter-to-model mapping
  - Proper cohort splitting
  - Finds Seriality model
  - No unit suffixes on D50

Usage:
  python pipeline_copilot.py
  python pipeline_copilot.py --reference Book1.csv
  python pipeline_copilot.py --output my_results.csv

Backend, model, and vllm-url are hardcoded below (BACKEND, MODEL, VLLM_URL).
"""

# ─── HARDCODED RUNTIME CONFIG ─────────────────────────────────────────────────
BACKEND  = "vllm"
MODEL    = "mistralai/Mistral-7B-Instruct-v0.3"
VLLM_URL = "http://localhost:8001"
OLLAMA_URL = "http://localhost:11434"
# Must match --max-model-len in run_pipeline.sh. Used to size the input-truncation
# guard so prompt + generated JSON never exceed the model's context window.
MAX_MODEL_LEN = 32768
# Pass 2 rows now carry per-parameter CI fields (~48 keys/row), so give the
# generation more headroom before a multi-row paper hits the cap and truncates.
MAX_TOKENS    = 4096
# ──────────────────────────────────────────────────────────────────────────────

import argparse
import os
import csv
import glob
import json
import re
import sys
import time
from collections import Counter, defaultdict, namedtuple
from datetime import datetime
from pathlib import Path

# ─── SCHEMA ───────────────────────────────────────────────────────────────────

# Column names match DB.xlsx ('DataToBeImported' sheet) EXACTLY, so the
# evaluator's "common columns" line up and nothing is dropped by a name
# mismatch. Each radiobiological parameter (D50, s, γ, m, n, k) gets its own
# 95%/68% CI lower/upper columns, mirroring the reference DB which repeats the
# CI headers once per parameter.
_PARAMS_WITH_CI = ["D50", "s", "γ", "m", "n", "k"]


def _ci_columns():
    cols = []
    for p in _PARAMS_WITH_CI:
        cols.append(p)
        cols += [f"{p} 95%CI lower limit", f"{p} 95%CI upper limit",
                 f"{p} 68%CI lower limit", f"{p} 68%CI upper limit"]
    return cols


CSV_COLUMNS = [
    "Article",
    "Structure", "Endpoint", "Grade", "Endpoint description",
    "Guideline", "Guideline Link",
    "Nº of Patients (N)", "nb Male", "nb Female", "Mean Age", "Age Range",
    "Clinical history", "Karnofsky Score(%)",
    "Tumour Site", "Sublocation", "Histologic finding", "AJCC stage", "TMN Stage",
    "FU duration", "FU periodicity",
    "Objective assessment", "Subjective Assessment", "Comments",
    "Time for the endpoint", "Time Model Endpoint Assessment",
    "GTV /CTV Volume", "PTV",
    "Total prescription dose / Gy", "Total Dose Range", "Dose /fraction /Gy",
    "Nb fractions /wk", "nb fractions / day", "Overall Treatment Time",
    "RT technique", "Planning Image", "planning slice thickness /cm",
    "Other Imaging", "slice thickness2 /cm",
    "Gantry direction /º", "Collimator direction /º", "Couch direction /º",
    "Acessories", "Fields description",
    "Energy /MV or MeV",
    "TPS name", "TPS version", "Dose calculation algorithm",
    "Calculation grid /mm3", "Tissue inhomogeneities corrections",
    "Treatment Unit", "IGRT imaging", "IGRT slice thickness /mm",
    "IGRT periodicity", "Imobilization system",
    "Other treatments", "Concomitant Chemotherapy",
    "Institution", "Date TT", "Date of Radiation Therapy (RT)",
    "Model", "Structure segmentation description", "Model Description",
    "α/β for correction of fractionation /Gy",
    "AIC", "Fitting method", "χ2", "p", "AUC", "XX Axis",
    # parameters + per-parameter CIs
    *_ci_columns(),
    "Veff",
    "First Author", "Title", "Journal reference", "Year", "DOI", "URL",
    "Other comments",
]


# ─── NORMALISATION ────────────────────────────────────────────────────────────

RT_TECHNIQUE_MAP = {
    "3d-conformal radiation therapy":          "3DCRT",
    "3d conformal radiation therapy":          "3DCRT",
    "3d-crt":                                  "3DCRT",
    "3dcrt":                                   "3DCRT",
    "conformal radiotherapy":                  "3DCRT",
    "conventional radiotherapy (crt)":         "3DCRT",
    "conventional radiotherapy":               "3DCRT",
    "conventional rt":                         "3DCRT",
    "crt":                                     "3DCRT",
    "whole brain radiation therapy":           "WBRT",
    "whole brain radiation therapy (wbrt)":    "WBRT",
    "whole brain radiotherapy":                "WBRT",
    "whole-brain radiotherapy":                "WBRT",
    "whole brain rt":                          "WBRT",
    "wbrt":                                    "WBRT",
    "3dcrt + wbrt":                            "3DCRT WBRT",
    "3dcrt wbrt":                              "3DCRT WBRT",
    "intensity-modulated radiation therapy":   "IMRT",
    "intensity-modulated radiotherapy":        "IMRT",
    "intensity-modulated radiotherapy (imrt)": "IMRT",
    "intensity modulated radiation therapy":   "IMRT",
    "intensity modulated radiotherapy":        "IMRT",
    "imrt":                                    "IMRT",
    "volumetric modulated arc therapy":        "VMAT",
    "vmat":                                    "VMAT",
    "stereotactic body radiation therapy":     "SBRT",
    "sbrt":                                    "SBRT",
    "stereotactic radiosurgery":               "SRS",
    "srs":                                     "SRS",
    "tomotherapy":                             "Tomotherapy",
    "proton therapy":                          "Proton",
    "proton beam therapy":                     "Proton",
}

STRUCTURE_NAME_MAP = {
    # Plurals → singular
    "parotid glands":         "Parotid gland",
    "parotid gland":          "Parotid gland",
    "parotid":                "Parotid gland",
    "parotids":               "Parotid gland",
    "lacrimal glands":        "Lacrimal gland",
    "lacrimal gland":         "Lacrimal gland",
    "lacrimal":               "Lacrimal gland",
    "salivary glands":        "Salivary glands",
    "salivary gland":         "Salivary glands",
    "submandibular gland":    "Submandibular gland",
    "submandibular glands":   "Submandibular gland",
    "spinal cord":            "Spinal cord",
    "brainstem":              "Brainstem",
    "brain stem":             "Brainstem",
    "optic nerve":            "Optic nerve",
    "optic nerves":           "Optic nerve",
    "optic chiasm":           "Optic chiasm",
    "cochlea":                "Cochlea",
    "cochleae":               "Cochlea",
    "lung":                   "Lung",
    "lungs":                  "Lung",
    "rectum":                 "Rectum",
    "bladder":                "Bladder",
    "esophagus":              "Esophagus",
    "oesophagus":             "Esophagus",
    "liver":                  "Liver",
    "kidney":                 "Kidney",
    "kidneys":                "Kidney",
    "heart":                  "Heart",
    "larynx":                 "Larynx",
    "mandible":               "Mandible",
    "oral cavity":            "Oral cavity",
    "pharynx":                "Pharynx",
}

TIME_POINT_MAP = {
    "6 weeks":          "wk 6",
    "6weeks":           "wk 6",
    "week 6":           "wk 6",
    "at 6 weeks":       "wk 6",
    "after 6 weeks":    "wk 6",
    "6 months":         "6 m",
    "6months":          "6 m",
    "6-month":          "6 m",
    "at 6 months":      "6 m",
    "after 6 months":   "6 m",
    "1 year":           "12 m",
    "12 months":        "12 m",
    "12-month":         "12 m",
    "at 12 months":     "12 m",
    "after 12 months":  "12 m",
    "2 years":          "24 m",
    "24 months":        "24 m",
    "3 years":          "36 m",
    "5 years":          "60 m",
    "1 month post-rt":  "1 month postRT",
    "1 month post rt":  "1 month postRT",
    "1 month after rt": "1 month postRT",
    "1month postrt":    "1 month postRT",
    "3 months":         "3 m",
    "18 months":        "18 m",
    "13 weeks":         "wk 13",
    "13th week":        "wk 13",
}

TUMOUR_SITE_MAP = {
    "head and neck": "H&N",
    "head & neck":   "H&N",
    "h and n":       "H&N",
    "h&n":           "H&N",
    "hn":            "H&N",
    "head/neck":     "H&N",
    "brain":         "Brain",
    "lung":          "Lung",
    "prostate":      "Prostate",
    "breast":        "Breast",
    "rectum":        "Rectum",
    "rectal":        "Rectum",
    "cervix":        "Cervix",
    "oesophagus":    "Oesophagus",
    "esophagus":     "Oesophagus",
    "liver":         "Liver",
    "pancreas":      "Pancreas",
    "bladder":       "Bladder",
    "lymphoma":      "Lymphoma",
    "spine":         "Spine",
}

MODEL_NAME_MAP = {
    "lyman-kutcher-burman":         "LKB",
    "lyman kutcher burman":         "LKB",
    "lyman-kutcher-burman (lkb)":   "LKB",
    "lyman kutcher burman (lkb)":   "LKB",
    "lkb model":                    "LKB",
    "lkb":                          "LKB",
    "lyman":                        "LKB",
    "lyman model":                  "LKB",
    "lyman ntcp":                   "LKB",
    "relative seriality":           "Seriality",
    "relative seriality (rs)":      "Seriality",
    "relative seriality model":     "Seriality",
    "rs model":                     "Seriality",
    "rs":                           "Seriality",
    "seriality":                    "Seriality",
    "seriality model":              "Seriality",
    "s model":                      "Seriality",
    "s":                            "Seriality",
    "critical volume":              "Critical Volume",
    "critical volume model":        "Critical Volume",
    "critical volume (cv)":         "Critical Volume",
    "cv model":                     "Critical Volume",
    "cv":                           "Critical Volume",
    "logistic":                     "Logistic",
    "logistic regression":          "Logistic",
    "logistic model":               "Logistic",
    "mv logistic":                  "Logistic",
    "multivariable logistic":       "Logistic",
    "multivariate logistic":        "Logistic",
    "poisson":                      "Poisson",
    "poisson model":                "Poisson",
    "poisson-based":                "Poisson",
    "poisson based":                "Poisson",
    "probit":                       "Probit",
    "probit model":                 "Probit",
    "log-logistic":                 "Log-logistic",
    "log logistic":                 "Log-logistic",
    "loglogistic":                  "Log-logistic",
    "log-logistic model":           "Log-logistic",
}


def normalise(value, table: dict) -> str:
    if not value:
        return ""
    # LLM sometimes returns a list instead of a string
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if v)
    value = str(value)
    key = value.strip().lower()
    return table.get(key, value.strip())


def normalise_author(name: str) -> str:
    if not name:
        return name
    name  = name.strip()
    parts = name.split()
    if not parts:
        return name
    first = parts[0].rstrip(".")
    if len(first) <= 2:
        return parts[-1].title()
    return parts[0].title()


def normalise_s(value: str) -> str:
    if not value:
        return value
    v = value.strip()
    if "10-" in v:
        idx = v.find("10-")
        v   = v[:idx] + "10\u2013" + v[idx + 3:]
    return v


def strip_unit(value: str) -> str:
    if not value:
        return value
    v = value.strip()
    # Strip dose units including RBE variants and cGy (Fix C)
    v = re.sub(r'\s*c?Gy(?:\s*\([^)]*\))?\s*$', '', v, flags=re.I).strip()
    return v


def is_s_value(value: str) -> bool:
    """Detect if a value looks like an s parameter (very small or scientific notation)."""
    if not value:
        return False
    v = value.strip().lower()
    return "e-" in v or "10-" in v or "10\u2013" in v


# ─── PLACEHOLDER CLEANING ─────────────────────────────────────────────────────
# Mistral-7B ignores the "never write Not reported / N/A" instruction, so we
# strip those strings here. Without this they leak into the CSV as real values.
_PLACEHOLDERS = {
    "not reported", "not specified", "n/a", "na", "unknown", "none",
    "not available", "not stated", "not mentioned", "nr", "-", "--",
}


def clean_placeholder(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    if s.lower() in _PLACEHOLDERS:
        return ""
    return s


def strip_unit_clean(v) -> str:
    """Placeholder-aware strip_unit: clean first, then drop a trailing dose unit."""
    s = clean_placeholder(v)
    return re.sub(r'\s*c?Gy(?:\s*\([^)]*\))?\s*$', '', s, flags=re.I).strip()


# ─── GRADE ↔ ENDPOINT SPLIT ───────────────────────────────────────────────────
# Papers name a toxicity with its grade baked into the phrase ("Grade ≥ 2
# xerostomia", "Rectal bleeding (grade II)", "G2 Proctitis", "Esophagitis grade
# 2+") and the model copies that whole phrase into Endpoint. The CSV wants the
# two apart: Endpoint = "Xerostomia", Grade = "≥2". These helpers pull the grade
# qualifier out of the endpoint text and normalise every grade to one spelling.

_ROMAN_GRADE = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5"}

# Unicode spaces the LLM copies straight out of the PDF (thin/narrow/no-break).
_ODD_SPACES = "\u2009\u202f\u00a0\u2007\u200a\u2005"

_GE = r"(?:>=|=>|≥|⩾)"                      # "greater than or equal"
_N  = r"([0-9]|IV|III|II|I)"                # arabic or roman grade number
_UP = r"(?:\+|or\s+(?:higher|greater|more|worse|above)|and\s+(?:higher|above))"


def _tidy_spaces(s: str) -> str:
    for ch in _ODD_SPACES:
        s = s.replace(ch, " ")
    return re.sub(r"\s+", " ", s).strip()


def _grade_num(tok: str) -> str:
    """'ii' → '2', '3' → '3'."""
    t = tok.strip().lower()
    return _ROMAN_GRADE.get(t, t)


# Ordered: the most specific qualifier must match before the plainer one, or
# "grade ≥ 2" would be read as a bare "grade 2".
_GRADE_PATTERNS: list[tuple[str, "callable"]] = [
    # "any grade" / "grade any"
    (r"\b(?:any\s+grade|grade\s+any)\b",
     lambda m: "any"),
    # "grade ≥ 2", "grade of >= 2", "≥ grade 2", "≥G2"
    (rf"\bgrades?\s*(?:of\s*)?{_GE}\s*{_N}\b",
     lambda m: "≥" + _grade_num(m.group(1))),
    (rf"{_GE}\s*grades?\s*{_N}\b",
     lambda m: "≥" + _grade_num(m.group(1))),
    (rf"{_GE}\s*G\s*([0-9])\b",
     lambda m: "≥" + m.group(1)),
    # "grade 2+", "grade 2 or higher"
    (rf"\bgrades?\s*{_N}\s*{_UP}",
     lambda m: "≥" + _grade_num(m.group(1))),
    # "grade 2-3", "grade 1 to 2"
    (rf"\bgrades?\s*{_N}\s*(?:[-–—]|\bto\b)\s*{_N}\b",
     lambda m: f"{_grade_num(m.group(1))}-{_grade_num(m.group(2))}"),
    # "grade 2", "grade II"
    (rf"\bgrades?\s*{_N}\b",
     lambda m: _grade_num(m.group(1))),
    # bare "G2+" / "G2" table shorthand (NOT "GR2B", "G3CTC" — those need \b)
    (r"\bG\s?([0-9])\s*\+",
     lambda m: "≥" + m.group(1)),
    (r"\bG\s?([0-9])\b",
     lambda m: m.group(1)),
]

# Leftovers after the grade phrase is cut out of the endpoint text.
_EMPTY_BRACKETS = re.compile(r"\(\s*\)|\[\s*\]")
_EDGE_PUNCT     = re.compile(r"^[\s,;:\-–—/]+|[\s,;:\-–—/]+$")


def split_grade_from_endpoint(endpoint: str) -> tuple[str, str]:
    """
    ("Grade ≥ 2 xerostomia", …) → ("Xerostomia", "≥2")

    Returns (endpoint_without_grade, grade). If no grade qualifier is present
    the endpoint comes back tidied and the grade is "".
    """
    text = _tidy_spaces(clean_placeholder(endpoint))
    if not text:
        return "", ""

    grade = ""
    for pattern, fmt in _GRADE_PATTERNS:
        m = re.search(pattern, text, flags=re.I)
        if not m:
            continue
        grade = fmt(m)
        text  = text[:m.start()] + " " + text[m.end():]
        break

    if not grade:
        return text, ""

    # "Rectal bleeding (grade ≥ 2)" leaves "Rectal bleeding ( )" behind.
    text = _EMPTY_BRACKETS.sub(" ", text)
    text = _EDGE_PUNCT.sub("", _tidy_spaces(text))
    # "Grade ≥ 2 xerostomia" → "xerostomia" → "Xerostomia"
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text, grade


# Whole-string grade spellings, so a Grade cell like "≥20 pt increase" (which is
# not a grade at all) is left exactly as the model wrote it.
_GRADE_ONLY: list[tuple[str, "callable"]] = [
    (rf"^{_GE}\s*(?:grade\s*|G)?{_N}$",           lambda m: "≥" + _grade_num(m.group(1))),
    (rf"^(?:grade\s*|G)?{_N}\s*{_UP}$",           lambda m: "≥" + _grade_num(m.group(1))),
    (rf"^(?:grade\s*|G)?{_N}\s*[-–—]\s*(?:G)?{_N}$",
     lambda m: f"{_grade_num(m.group(1))}-{_grade_num(m.group(2))}"),
    (rf"^(?:grade\s*|G){_N}$",                    lambda m: _grade_num(m.group(1))),
    (rf"^{_N}$",                                  lambda m: _grade_num(m.group(1))),
    (r"^any(?:\s+grade)?$",                       lambda m: "any"),
]


def normalise_grade(value) -> str:
    """'≥ 2' → '≥2', 'G1' → '1', '3+' → '≥3', 'II' → '2'. Non-grades pass through."""
    v = _tidy_spaces(clean_placeholder(value))
    if not v:
        return ""
    for pattern, fmt in _GRADE_ONLY:
        m = re.match(pattern, v, flags=re.I)
        if m:
            return fmt(m)
    return v


def fix_grade_endpoint(r: dict) -> bool:
    """
    Move any grade qualifier out of Endpoint and into Grade, in place.
    Returns True if the row's Endpoint changed.
    """
    endpoint, from_endpoint = split_grade_from_endpoint(r.get("Endpoint", ""))
    existing = normalise_grade(r.get("Grade", ""))
    changed  = endpoint != _tidy_spaces(clean_placeholder(r.get("Endpoint", "")))

    # The endpoint phrase is verbatim from the paper, so it outranks a Grade the
    # model filled in separately — except when it is only the vague "any grade"
    # and we already have something specific.
    if from_endpoint and not (from_endpoint == "any" and existing and existing != "any"):
        grade = from_endpoint
    else:
        grade = existing

    r["Endpoint"] = endpoint
    r["Grade"]    = grade
    return changed


# ─── PER-PARAMETER CI ROUTING ─────────────────────────────────────────────────
# Pass 2 now emits a CI per parameter, with ASCII keys ("gamma_CI95_low"), so
# each interval lands on the parameter it actually describes instead of all
# being attached to D50. The CSV columns use the Greek "γ", so this map converts
# the emitted key prefix → CSV column prefix. The tables-only Pass 3 still emits
# a single generic CI block per row (CI_95_low/high, …); _route_cis routes that
# to D50 as a fallback.
_CI_PARAM_KEYS = {"D50": "D50", "s": "s", "gamma": "γ", "m": "m", "n": "n"}
_CI_KINDS = (("CI95_low",  "95%CI lower limit"),
             ("CI95_high", "95%CI upper limit"),
             ("CI68_low",  "68%CI lower limit"),
             ("CI68_high", "68%CI upper limit"))


def _route_cis(r: dict, row_out: dict):
    """Route each parameter's confidence interval to its own CSV columns.

    Pass 2 now reports a CI per parameter (e.g. gamma_CI95_low), so a Lyman fit
    can carry separate CIs for D50, m and n instead of all being forced onto
    D50. Falls back to the legacy single-CI-per-row form (CI_95_low/…, routed to
    D50) that the tables-only Pass 3 still emits."""
    routed_any = False
    for pk, pc in _CI_PARAM_KEYS.items():
        for kind, suffix in _CI_KINDS:
            val = r.get(f"{pk}_{kind}")
            if val:
                row_out[f"{pc} {suffix}"] = strip_unit_clean(val)
                routed_any = True
    if not routed_any:
        for src, dst in (("CI_95_low",  "D50 95%CI lower limit"),
                         ("CI_95_high", "D50 95%CI upper limit"),
                         ("CI_68_low",  "D50 68%CI lower limit"),
                         ("CI_68_high", "D50 68%CI upper limit")):
            if r.get(src):
                row_out[dst] = strip_unit_clean(r[src])


# ─── COLUMN REGISTRY (single source of truth) ────────────────────────────────
# The results-CSV columns — their SET, ORDER, and NAMES — come from the first
# row of Column_Variables.xlsx (the manual DB template). SOURCE_MAP below wires
# each data-bearing column to the model field it comes from; every column NOT in
# SOURCE_MAP is written empty (TYPE, Unit, Modality, IGNORE, PAPER nb, new blank
# columns…). From this one map we ALSO generate the Pass-1/Pass-2 prompt field
# templates and JSON schemas, so the prompt, the schema, the routing and the CSV
# can never drift apart. To add + extract a NEW variable you now only:
#   1. add its column to Column_Variables.xlsx, and
#   2. add one SOURCE_MAP line mapping that column to a model field.
# The prompt field, the schema field, and the CSV routing all follow automatically.
_COLUMN_XLSX = "Column_Variables.xlsx"

# Parameter columns, and the bare CI headers that follow each of them in the
# Excel. The six repeated "95%CI lower limit" cells are qualified with the
# preceding parameter ("D50 95%CI lower limit", …) so every column name is
# unique and matches _route_cis' output.
_PARAM_NAMES = ["D50", "s", "γ", "m", "n", "k"]
_CI_SUFFIXES = ("95%CI lower limit", "95%CI upper limit",
                "68%CI lower limit", "68%CI upper limit")
_CI_BARE = set(_CI_SUFFIXES)
# model JSON key per display parameter, and which params carry a CI block
# (mirrors _CI_PARAM_KEYS above: k has no CI).
_PARAM_JSON = {"D50": "D50", "s": "s", "γ": "gamma", "m": "m", "n": "n", "k": "k"}
_CI_JSON_PARAMS = ["D50", "s", "gamma", "m", "n"]

# A column spec. kind:
#   "field"    → pull first non-empty of `sources` ((scope, json_key); scope is
#                'p'aper / 'c'ohort / 'r'esult), optionally `transform`, else `default`
#   "param"    → one of D50/s/γ/m/n/k (model-aware blanking, handled in flatten)
#   "param_ci" → a per-parameter CI column (filled by _route_cis)
Spec = namedtuple("Spec", "kind sources transform default")


def _f(*sources, transform=None, default=""):
    return Spec("field", sources, transform, default)


def _norm(table):
    return lambda v: normalise(v, table)


_PARAM = Spec("param", (), None, "")
_PCI = Spec("param_ci", (), None, "")

SOURCE_MAP = {
    "Structure":                          _f(("r", "Structure"), transform=_norm(STRUCTURE_NAME_MAP)),
    "Endpoint":                           _f(("r", "Endpoint")),
    "Grade":                              _f(("r", "Grade"), transform=normalise_grade),
    "Endpoint description":               _f(("r", "Endpoint_description")),
    "Guideline":                          _f(("r", "Guideline")),
    "Guideline Link":                     _f(("r", "Guideline_Link")),
    "Nº of Patients (N)":                 _f(("c", "N_Patients")),
    "nb Male (#)":                        _f(("c", "nb_Male")),
    "nb Female /%":                       _f(("c", "nb_Female")),
    "Mean Age":                           _f(("c", "Mean_Age")),
    "Age Range":                          _f(("c", "Age_Range")),
    "Clinical history":                   _f(("c", "Clinical_history")),
    "Karnofsky Score(%)":                 _f(("c", "Karnofsky_Score")),
    "Tumour Site":                        _f(("c", "Tumour_Site"), transform=_norm(TUMOUR_SITE_MAP)),
    "Sublocation":                        _f(("c", "Sublocation")),
    "Histologic finding":                 _f(("c", "Histologic_finding")),
    "AJCC stage":                         _f(("c", "AJCC_stage")),
    "TMN Stage":                          _f(("c", "TMN_Stage")),
    "FU duration":                        _f(("r", "FU_duration"), ("p", "FU_duration")),
    "FU periodicity":                     _f(("p", "FU_periodicity")),
    "Objective assessment":               _f(("r", "Objective_assessment"), ("p", "Objective_assessment")),
    "Subjective Assessment":              _f(("r", "Subjective_assessment"), ("p", "Subjective_assessment")),
    "Time Model Endpoint Assessment":     _f(("r", "Time_Endpoint"), transform=_norm(TIME_POINT_MAP)),
    "GTV /CTV Volume":                    _f(("c", "GTV_CTV_Volume")),
    "PTV":                                _f(("c", "PTV_Volume")),
    "Total prescription dose / Gy or DESCRIPTION OF PRESCRIPTION": _f(("c", "Dose_Total")),
    "Total Dose Range":                   _f(("c", "Dose_Range")),
    "Dose /fraction /Gy":                 _f(("c", "Dose_Frac")),
    "Nb fractions /wk":                   _f(("c", "Nb_fractions_wk")),
    "nb fractions / day":                 _f(("c", "Nb_fractions_day")),
    "Overall Treatment Time":             _f(("p", "Overall_Treatment_Time")),
    "RT technique":                       _f(("c", "RT_Technique"), transform=_norm(RT_TECHNIQUE_MAP)),
    "Planning Image":                     _f(("p", "Planning_Image")),
    "planning slice thickness /cm":       _f(("c", "Slice_thickness")),
    "Other Imaging":                      _f(("p", "Other_Imaging")),
    "slice thickness2 /cm":               _f(("p", "Slice_thickness2")),
    "Gantry direction /º":                _f(("c", "Gantry_direction")),
    "Collimator direction /º":            _f(("c", "Collimator_direction")),
    "Couch direction /º":                 _f(("c", "Couch_direction")),
    "Acessories":                         _f(("c", "Accessories")),
    "Fields description":                 _f(("c", "Fields_description")),
    "Energy /MV or MeV":                  _f(("c", "Energy")),
    "TPS name":                           _f(("c", "TPS_name")),
    "TPS version":                        _f(("p", "TPS_version")),
    "Dose calculation algorithm":         _f(("p", "Dose_algorithm")),
    "Calculation grid /mm3":              _f(("p", "Grid")),
    "Tissue inhomogeneities corrections": _f(("p", "Inhomogeneity")),
    "Treatment Unit":                     _f(("p", "Treatment_Unit")),
    "IGRT imaging":                       _f(("p", "IGRT_imaging")),
    "IGRT slice thickness /mm":           _f(("p", "IGRT_slice_thickness")),
    "IGRT periodicity":                   _f(("c", "IGRT_periodicity")),
    "Imobilization system":               _f(("p", "Immobilization")),
    "Other treatments":                   _f(("p", "Surgery")),
    "Concomitant Chemotherapy":           _f(("c", "Chemo")),
    "Institution":                        _f(("p", "Institution")),
    "Date TT":                            _f(("p", "Date_TT")),
    "Model":                              _f(("r", "Model"), transform=_norm(MODEL_NAME_MAP)),
    "Structure segmentation description": _f(("r", "Structure_segmentation")),
    "Model Description":                  _f(("r", "Model_description")),
    "α/β for correction of fractionation /Gy": _f(("p", "Alpha_beta"), default="3"),
    "AIC":                                _f(("r", "AIC")),
    "Fitting method":                     _f(("r", "Fitting_method")),
    "χ2":                                 _f(("r", "Chi2")),
    "p":                                  _f(("r", "p_value")),
    "AUC":                                _f(("r", "AUC")),
    "Veff":                               _f(("r", "Veff")),
    "XX Axis":                            _f(("r", "XX_axis")),
    "First Author":                       _f(("p", "First_Author"), transform=normalise_author),
    "Title":                              _f(("p", "Title")),
    "Journal reference":                  _f(("p", "Journal")),
    "Year":                               _f(("p", "Year")),
    "DOI":                                _f(("p", "DOI")),
    "URL":                                _f(("p", "URL")),
}
# Parameters and their per-parameter CI columns (added programmatically so the
# names always match _route_cis and the Excel's repeated CI headers).
for _pn in _PARAM_NAMES:
    SOURCE_MAP[_pn] = _PARAM
    for _suf in _CI_SUFFIXES:
        SOURCE_MAP[f"{_pn} {_suf}"] = _PCI


def _canonical_headers(raw_cells):
    """Turn the Excel's raw first-row cells into a unique, routable column list:
    qualify bare CI headers with their parameter, and suffix any other duplicate
    ('Comments', 'Comments (2)', …) so csv.DictWriter gets unique field names."""
    out, seen, last_param = [], Counter(), None
    for cell in raw_cells:
        if cell is None:
            continue
        name = str(cell).strip()
        if not name:
            continue
        if name in _PARAM_NAMES:
            last_param = name
        elif name in _CI_BARE and last_param:
            name = f"{last_param} {name}"
        seen[name] += 1
        if seen[name] > 1:
            name = f"{name} ({seen[name]})"
        out.append(name)
    return out


def _load_columns_from_xlsx(fname=_COLUMN_XLSX):
    """Read + canonicalise the first row of Column_Variables.xlsx. Returns []
    (→ caller keeps the built-in fallback) if openpyxl or the file is missing."""
    here = Path(__file__).resolve().parent
    candidates = [Path.cwd() / fname, here / fname,
                  here.parent / "training-data" / fname,
                  here.parent.parent / "article_data_processing" / "training-data" / fname]
    path = next((p for p in candidates if p.exists()), None)
    if path is None:
        print(f"  ⚠ {fname} not found; using built-in column list.", file=sys.stderr)
        return []
    try:
        import openpyxl  # type: ignore
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        ws = wb[wb.sheetnames[0]]
        raw = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        return _canonical_headers(raw)
    except Exception as e:  # openpyxl missing, unreadable file, empty sheet…
        print(f"  ⚠ Could not read {fname} ({e}); using built-in column list.",
              file=sys.stderr)
        return []


# "Article" is the pipeline's own provenance key (source filename) — it is not a
# variable in the DB template, so it is prepended here rather than read from the
# Excel. CSV_COLUMNS (the hardcoded list defined earlier) stays as the offline
# fallback when the Excel can't be read.
_EXCEL_COLUMNS = _load_columns_from_xlsx()
if _EXCEL_COLUMNS:
    CSV_COLUMNS = ["Article"] + _EXCEL_COLUMNS

# Warn if a wired column name no longer matches any real column — catches a
# rename in the Excel or a typo in SOURCE_MAP before it silently drops data.
_unmatched = [c for c, s in SOURCE_MAP.items()
              if s.kind == "field" and c not in CSV_COLUMNS]
if _unmatched:
    print(f"  ⚠ {len(_unmatched)} SOURCE_MAP column(s) not in the results header "
          f"(data won't be written): {_unmatched}", file=sys.stderr)


def _generate_field_lists():
    """Derive the Pass-1/Pass-2 model field lists from SOURCE_MAP, in column
    order. This is what keeps the prompts + schemas in lockstep with the CSV."""
    paper, cohort, result = [], [], []
    bucket = {"p": paper, "c": cohort, "r": result}
    for col in CSV_COLUMNS:
        spec = SOURCE_MAP.get(col)
        if spec is None or spec.kind != "field":
            continue
        for scope, key in spec.sources:
            if key not in bucket[scope]:
                bucket[scope].append(key)
    # Parameters + per-parameter CI, in the model's ASCII key form.
    params = []
    for pn in _PARAM_NAMES:
        jk = _PARAM_JSON[pn]
        params.append(jk)
        if jk in _CI_JSON_PARAMS:
            params += [f"{jk}_{s}" for s in ("CI95_low", "CI95_high",
                                             "CI68_low", "CI68_high")]
    return paper, cohort, result, params


_PAPER_KEYS, _COHORT_KEYS, _RESULT_KEYS, _PARAM_KEYS = _generate_field_lists()

_PASS1_PAPER_FIELDS = _PAPER_KEYS
_PASS1_COHORT_FIELDS = ["cohort_id"] + _COHORT_KEYS
_PASS2_ROW_FIELDS = ["cohort_id"] + _RESULT_KEYS + _PARAM_KEYS
# Pass 3 (tables-only recovery) keeps its own compact, generic-CI schema.
_PASS3_ROW_FIELDS = [
    "Structure", "Endpoint", "Grade", "Model", "D50", "CI_95_low", "CI_95_high",
    "s", "gamma", "m", "n", "p_value", "AUC", "Fitting_method",
]


def _json_skeleton(fields, **defaults):
    """A pretty-printed JSON object of {field: default_or_empty}, for embedding
    the exact field set into a prompt template."""
    return json.dumps({f: defaults.get(f, "") for f in fields},
                      indent=2, ensure_ascii=False)


_PASS1_JSON = json.dumps(
    {"paper": {f: ("3" if f == "Alpha_beta" else "") for f in _PASS1_PAPER_FIELDS},
     "cohorts": [{f: ("1" if f == "cohort_id" else "") for f in _PASS1_COHORT_FIELDS}]},
    indent=2, ensure_ascii=False)
# The Pass-2 skeleton shows THREE rows on purpose. The model imitates the shape
# it is shown, and a skeleton holding a single row reads as "one row per paper"
# however loudly the prose above it says otherwise: in the 2026-08-25 run Pass 2
# returned exactly one row for 72 of 75 articles, with no answer anywhere near
# the token cap, so the cause was the example and not the budget.
# The first row carries the full field list, so every name the grammar accepts is
# visible. The next two are deliberately short, which demonstrates the compact
# form the prompt asks for further down, shows a second cohort_id, and shows two
# different model families with their own parameter sets. Two short rows cost a
# few dozen tokens, where three full rows would cost another 94 field lines.
_PASS2_EXAMPLE_LKB = ["cohort_id", "Structure", "Endpoint", "Grade", "Model",
                      "D50", "m", "n"]
_PASS2_EXAMPLE_SERIALITY = ["cohort_id", "Structure", "Endpoint", "Grade", "Model",
                            "D50", "s", "gamma"]
_PASS2_JSON = json.dumps(
    {"rows": [
        {f: ("1" if f == "cohort_id" else "") for f in _PASS2_ROW_FIELDS},
        {f: ("1" if f == "cohort_id" else "") for f in _PASS2_EXAMPLE_LKB},
        {f: ("2" if f == "cohort_id" else "") for f in _PASS2_EXAMPLE_SERIALITY},
    ]},
    indent=2, ensure_ascii=False)


# ─── JSON PARSING ─────────────────────────────────────────────────────────────

def _repair_truncated_json(s: str):
    """Best-effort recovery for a JSON object that was cut off mid-generation
    (e.g. a rare max_tokens truncation). Closes an unterminated trailing string
    and any unbalanced braces/brackets, dropping a dangling comma, then parses.
    Returns a dict on success or None. Purely client-side, so it can never break
    the model call — it only rescues data that would otherwise be lost."""
    s = s.rstrip()
    if not s:
        return None
    # Walk the text tracking whether we end inside an (unterminated) string and
    # what braces/brackets remain open. Quotes inside strings are escaped-aware.
    stack: list[str] = []
    in_str = False
    esc = False
    for ch in s:
        if esc:
            esc = False
            continue
        if ch == "\\":
            esc = True
            continue
        if ch == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if ch in "{[":
            stack.append(ch)
        elif ch == "}" and stack and stack[-1] == "{":
            stack.pop()
        elif ch == "]" and stack and stack[-1] == "[":
            stack.pop()
    if in_str:
        s += '"'
    s = s.rstrip()
    if s.endswith(","):
        s = s[:-1]
    for opener in reversed(stack):
        s += "}" if opener == "{" else "]"
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return None


def _strip_surrogates(obj):
    """Recursively drop lone UTF-16 surrogate code points from every string in a
    parsed-JSON structure. The model can emit an unpaired \\uD800-\\uDFFF escape
    (half of an emoji surrogate pair); json.loads turns it into a lone Python
    surrogate that has no valid UTF-8 encoding, which later crashes the CSV
    writer — and any print of the text — with "surrogates not allowed" (job
    403820 died at writerows on '\\ud83c'). Sanitising here, at the single point
    where model JSON enters the pipeline, keeps every downstream consumer safe.
    Properly-paired emoji are unaffected: json.loads has already combined them
    into normal astral characters that encode to UTF-8 fine."""
    if isinstance(obj, str):
        # encode/decode with 'ignore' silently discards only the code points
        # that can't be UTF-8 encoded (i.e. the lone surrogates).
        return obj.encode("utf-8", "ignore").decode("utf-8")
    if isinstance(obj, dict):
        return {k: _strip_surrogates(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_strip_surrogates(v) for v in obj]
    return obj


def parse_json(text: str) -> dict:
    raw   = text
    text  = text.strip()
    start = text.find("{")
    end   = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        text = text[start : end + 1]
    try:
        return _strip_surrogates(json.loads(text))
    except json.JSONDecodeError as e:
        # Before giving up, try to repair a truncated object so a mid-string
        # cutoff yields partial rows instead of losing the whole paper.
        if start != -1:
            repaired = _repair_truncated_json(raw.strip()[start:])
            if repaired is not None:
                return _strip_surrogates(repaired)
        # Surface what the model actually returned instead of an opaque
        # "Expecting value: line 1 column 1 (char 0)".
        snippet = (raw.strip()[:200] or "<empty>").replace("\n", " ")
        raise ValueError(f"{e}; raw output began: {snippet!r}") from e


def _warn_on_bad_completion(choice: dict, usage: dict | None) -> None:
    """Surface degenerate model output that would otherwise be masked.

    A max_tokens truncation (finish_reason == 'length') is the signature of the
    "runs to the token cap and yields empty rows" failure (job 403804): every
    pass generates ~MAX_TOKENS of degenerate content, gets cut off, and
    _repair_truncated_json then salvages a valid-but-empty object — so the pass
    looks fine in the log while extracting nothing. Print the finish_reason, the
    generated-token count, and a head+tail snippet so the combined log shows what
    the model actually emitted. Set EXTRACT_DEBUG=1 to dump the full raw text."""
    text   = choice.get("text", "") or ""
    finish = choice.get("finish_reason")
    gen    = (usage or {}).get("completion_tokens")
    if finish == "length":
        head = text[:200].replace("\n", " ")
        tail = text[-200:].replace("\n", " ")
        print(f"    ⚠ output TRUNCATED at max_tokens (finish_reason={finish}, "
              f"{gen} tok) — degenerate generation loop likely; rows may be "
              f"empty.\n        head={head!r}\n        tail={tail!r}",
              file=sys.stderr)
    if os.environ.get("EXTRACT_DEBUG"):
        print(f"    [EXTRACT_DEBUG] finish={finish} tok={gen} raw={text!r}",
              file=sys.stderr)


# ─── VARIABLE GUIDANCE (Variables.xlsx + QA_RT.txt fallback) ─────────────────
#
# Priority source: Variables.xlsx  (columns:
#     Variable | Context | Type | Only possible options | Questions)
# Fallback:       QA_RT.txt
#
# "Only possible options" gives the LLM a controlled vocabulary per variable,
# which dramatically improves consistency for categorical fields (RT technique,
# Grade, Guideline, Model, Structure, Endpoint, TPS name, etc.).

# Which pass each variable belongs to:
#   "pass1" = paper-level or cohort-level metadata (Pass 1)
#   "pass2" = model result rows (Pass 2)
QA_VAR_SCOPE = {
    # ── Pass 2: per-model-result fields ───────────────────────────────
    "D50":                                "pass2",
    "s":                                  "pass2",
    "gamma":                              "pass2",
    "gamma (γ)":                          "pass2",
    "m":                                  "pass2",
    "n":                                  "pass2",
    "k":                                  "pass2",
    "α/β for correction of fractionation":"pass2",
    "Model":                              "pass2",
    "Fitting method":                     "pass2",
    "XX axis":                            "pass2",
    "Structure":                          "pass2",
    "Endpoint":                           "pass2",
    "Endpoint description":               "pass2",
    "Grade":                              "pass2",
    "Guideline":                          "pass2",
    "Guideline Link":                     "pass2",
    "Time for the endpoint":              "pass2",
    "Time Model Endpoint Assessment":     "pass2",
    "Structure segmentation description": "pass2",
    "AIC":                                "pass2",
    "AUC":                                "pass2",
    "p":                                  "pass2",
    "Number of Patients (N)":             "pass2",
    "Number of patients":                 "pass2",

    # ── Pass 1: paper / cohort metadata ───────────────────────────────
    "Date TT (Treatment Date)":           "pass1",
    "Date TT":                            "pass1",
    "Date of Radiation Therapy (RT)":     "pass1",
    "Institution":                        "pass1",
    "Treatment unit":                     "pass1",
    "Energy (MV or MeV)":                 "pass1",
    "Energy /MV or MeV (detailed)":       "pass1",
    "Energy":                             "pass1",
    "RT technique":                       "pass1",
    "Fields description":                 "pass1",
    "TPS name":                           "pass1",
    "Planning Image":                     "pass1",
    "Dose calculation algorithm":         "pass1",
    "Total prescription dose / Gy":       "pass1",
    "Total Dose Range":                   "pass1",
    "Dose/fraction/Gy":                   "pass1",
    "No. of fractions/wk":                "pass1",
    "No. of fractions/day":               "pass1",
    "Overall Treatment Time":             "pass1",
    "FU duration":                        "pass1",
    "Objective Assessment":               "pass1",
    "Subjective Assessment":              "pass1",
    "Tumour Site":                        "pass1",
    "Tumor site":                         "pass1",
    "nb Male":                            "pass1",
    "nb Female":                          "pass1",
    "Mean Age":                           "pass1",
    "Age Range":                          "pass1",
    "Other treatments":                   "pass1",
    "Concomitant Chemotherapy":           "pass1",
    "First Author":                       "pass1",
    "Title":                              "pass1",
    "Journal reference":                  "pass1",
    "Year":                               "pass1",
    "DOI":                                "pass1",
    "URL":                                "pass1",
}


def parse_variables_xlsx(xlsx_path: str = "../training-data/Variables.xlsx") -> dict[str, dict]:
    """
    Parse Variables.xlsx into {variable_name: {description, questions,
                                                 scope, type, options}}.

    Expected columns (header row 1):
        A = (section label, ignored)
        B = Variable
        C = Context
        D = Type               ("numeric", "string", "code", ...)
        E = Only possible options
        F = Questions          (newline-separated bullets)

    Returns {} if the file or openpyxl is unavailable.
    """
    p = Path(xlsx_path)
    if not p.exists():
        p = Path(__file__).parent / xlsx_path
    if not p.exists():
        return {}

    try:
        import openpyxl  # type: ignore
    except ImportError:
        print(
            "  ⚠ openpyxl not installed — cannot read Variables.xlsx "
            "(run: pip install openpyxl). Falling back to QA_RT.txt.",
            file=sys.stderr,
        )
        return {}

    try:
        wb = openpyxl.load_workbook(p, data_only=True, read_only=True)
    except Exception as e:
        print(f"  ⚠ Could not open {p}: {e}. Falling back to QA_RT.txt.",
              file=sys.stderr)
        return {}

    # Use the first sheet if "Variables" isn't present
    sheet_name = "Variables" if "Variables" in wb.sheetnames else wb.sheetnames[0]
    ws = wb[sheet_name]

    blocks: dict[str, dict] = {}
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        # Guard: some sheets have fewer/more columns
        row = list(row) + [None] * (6 - len(row))
        _section, var, ctx, typ, options, questions = row[:6]

        if not var:
            continue
        var = str(var).strip()
        if not var or var.lower() == "variable":
            continue

        description = (str(ctx).strip() if ctx else "")
        type_str    = (str(typ).strip() if typ else "")
        options_str = (str(options).strip() if options else "")

        # Questions cell: split on newlines, strip leading bullets/markers
        q_list: list[str] = []
        if questions:
            for raw in str(questions).splitlines():
                q = raw.strip().lstrip("•-*·").strip()
                if q:
                    q_list.append(q)

        blocks[var] = {
            "description": description,
            "questions":   q_list,
            "scope":       _resolve_scope(var),
            "type":        type_str,
            "options":     options_str,
        }

    return blocks


def parse_qa_file(qa_path: str = "../training-data/QA_RT.txt") -> dict[str, dict]:
    """
    Parse QA_RT.txt into {variable_name: {description, questions, scope}}.
    Returns empty dict if file not found. Kept as a fallback source.
    """
    p = Path(qa_path)
    if not p.exists():
        # Also check next to the script itself
        p = Path(__file__).parent / qa_path
    if not p.exists():
        return {}

    text = p.read_text(encoding="utf-8")
    blocks: dict[str, dict] = {}
    current_var = None
    current_desc = ""
    current_questions: list[str] = []

    for line in text.splitlines():
        line = line.strip()
        if not line or line == "Variables":
            continue

        # Detect header: "D50 - The radiation dose…" or "gamma (γ) - Describes…"
        header_match = re.match(r'^(.+?)\s*[-–—]\s+(.+)$', line)
        if header_match and not line.endswith("?"):
            # Save previous block
            if current_var:
                scope = _resolve_scope(current_var)
                blocks[current_var] = {
                    "description": current_desc.strip(),
                    "questions": current_questions,
                    "scope": scope,
                    "type": "",
                    "options": "",
                }
            current_var = header_match.group(1).strip()
            current_desc = header_match.group(2).strip()
            current_questions = []
        elif line.endswith("?"):
            current_questions.append(line)
        elif current_var:
            current_desc += " " + line

    if current_var:
        scope = _resolve_scope(current_var)
        blocks[current_var] = {
            "description": current_desc.strip(),
            "questions": current_questions,
            "scope": scope,
            "type": "",
            "options": "",
        }

    return blocks


def _find_data_file(filename: str) -> Path | None:
    """
    Search the common project locations for a guidance file.
    Returns the first matching Path, or None.
    """
    here = Path(__file__).resolve().parent              # .../data_extraction/
    candidates = [
        Path.cwd() / filename,                          # CWD (project root if run from there)
        Path.cwd() / "article_data_processing" / "training-data" / filename,
        here / filename,                                # same dir as script
        here.parent / "training-data" / filename,       # ../training-data/  <-- canonical
        here.parent / filename,                         # ../
        here.parent.parent / filename,                  # ../../  (project root)
        here.parent.parent / "article_data_processing" / "training-data" / filename,
    ]
    for p in candidates:
        try:
            if p.exists():
                return p.resolve()
        except OSError:
            continue
    return None


def load_variable_guidance(xlsx_path: str = "Variables.xlsx",
                           qa_path: str = "QA_RT.txt") -> tuple[dict, str]:
    """
    Prefer Variables.xlsx; fall back to QA_RT.txt.
    Searches multiple common locations so the loader works no matter
    which directory the pipeline is launched from.
    Returns (blocks, source_label).
    """
    xlsx = _find_data_file(xlsx_path)
    if xlsx is not None:
        blocks = parse_variables_xlsx(str(xlsx))
        if blocks:
            return blocks, f"Variables.xlsx ({xlsx})"

    qa = _find_data_file(qa_path)
    if qa is not None:
        blocks = parse_qa_file(str(qa))
        if blocks:
            return blocks, f"QA_RT.txt ({qa})"

    # Diagnostic: tell the user exactly where we looked
    print("  ⚠ load_variable_guidance: searched the following locations and "
          "found nothing usable:", file=sys.stderr)
    for fn in (xlsx_path, qa_path):
        here = Path(__file__).resolve().parent
        for p in (Path.cwd() / fn,
                  here / fn,
                  here.parent / "training-data" / fn,
                  here.parent.parent / "article_data_processing" / "training-data" / fn):
            print(f"      • {p}", file=sys.stderr)
    return {}, "none"


def _resolve_scope(var_name: str) -> str:
    """Map a QA variable name to pass1 or pass2."""
    key = var_name.strip().lower()
    # Try exact match first
    for qa_key, scope in QA_VAR_SCOPE.items():
        if qa_key.lower() == key:
            return scope
    # Then try: the QA key appears as a whole word in the var name
    for qa_key, scope in QA_VAR_SCOPE.items():
        qk = qa_key.lower()
        if len(qk) > 2 and qk in key:  # skip short keys like "s"
            return scope
    return "pass2"


def build_qa_guidance(qa_data: dict[str, dict], scope: str) -> str:
    """
    Build a guidance block for a given scope ("pass1" or "pass2").
    Returns a string to append to the system prompt.

    Includes (when available from Variables.xlsx):
      • type hint         → tells the LLM the expected output format
      • allowed options   → controlled vocabulary for categorical fields
      • description       → concise definition
      • up to 2 questions → search hints
    """
    relevant = {k: v for k, v in qa_data.items() if v.get("scope") == scope}
    if not relevant:
        return ""

    lines = [
        "\n\nFIELD DEFINITIONS — use these to understand what to extract.",
        "When a field has 'Allowed values', pick the single closest match from "
        "that list (use the paper's wording only if nothing fits). When a field "
        "has an 'Expected values / range', use it as a sanity check on the "
        "extracted number.",
    ]
    for var_name, info in relevant.items():
        desc    = info.get("description", "")
        typ     = info.get("type", "")
        options = info.get("options", "")

        # Header line: • Variable [type]: description
        header = f"\n• {var_name}"
        if typ:
            header += f" [{typ}]"
        header += f": {desc}" if desc else ""
        lines.append(header)

        # Constrained vocabulary — the highest-value signal for the LLM
        if options:
            # Enumerations use ";" as a separator (e.g. "IMRT; 3DCRT; ...").
            # Ranges/hints start with words like "Typical", "Range", "Units".
            opt_lower = options.lower()
            if ";" in options and not opt_lower.startswith(
                ("typical", "range", "units", "unit", "4-digit")
            ):
                lines.append(f"    Allowed values (pick the closest): {options}")
            else:
                lines.append(f"    Expected values / range: {options}")

        # Up to 2 questions as search hints
        for q in (info.get("questions") or [])[:2]:
            lines.append(f"    → {q}")

    return "\n".join(lines)


# Load variable guidance once at module level: Variables.xlsx first, QA_RT.txt fallback
_QA_DATA, _QA_SOURCE = load_variable_guidance("Variables.xlsx", "QA_RT.txt")
_QA_PASS1_GUIDANCE = build_qa_guidance(_QA_DATA, "pass1")
_QA_PASS2_GUIDANCE = build_qa_guidance(_QA_DATA, "pass2")

if _QA_DATA:
    print(f"  ✓ Variable guidance loaded from {_QA_SOURCE}: "
          f"{len(_QA_DATA)} variable definitions")
    p1_count = sum(1 for v in _QA_DATA.values() if v["scope"] == "pass1")
    p2_count = sum(1 for v in _QA_DATA.values() if v["scope"] == "pass2")
    n_options = sum(1 for v in _QA_DATA.values() if v.get("options"))
    print(f"    Pass 1 enrichment: {p1_count} variables")
    print(f"    Pass 2 enrichment: {p2_count} variables")
    if n_options:
        print(f"    Controlled vocabulary (allowed values): {n_options} variables")
else:
    print("  ⚠ No variable guidance loaded (neither Variables.xlsx nor QA_RT.txt "
          "found); running with built-in prompts only.")


# ─── PASS 1: METADATA + COHORTS ──────────────────────────────────────────────

PASS1_SYSTEM = f"""You extract metadata from radiotherapy research papers into JSON.
Respond ONLY with valid JSON. No markdown. No text before or after.
IMPORTANT: If a value is not found in the paper, leave it as an empty string "". NEVER write "not specified", "not reported", "N/A", "unknown", or any placeholder — just use "".{_QA_PASS1_GUIDANCE}"""

# The JSON template (field set) is generated from SOURCE_MAP via _PASS1_JSON, so
# it always matches the schema and the CSV columns. Only the guidance text is
# hand-written here.
PASS1_PROMPT = """From this radiotherapy paper extract paper metadata and patient cohorts.

COHORT DEFINITION:
A cohort is a distinct patient group with its own N, RT technique, and dose.
One paper may have ONE or MULTIPLE cohorts.

HOW TO DETECT MULTIPLE COHORTS:
- Two different RT techniques applied to different patient groups (e.g. 3DCRT group vs IMRT group)
- Separate tables of results for different treatment groups
- Different N values reported for separate subgroups
If you see "N=157 conventional RT" and "N=64 IMRT" — those are TWO cohorts.
Do NOT sum them into one.

FORMATTING RULES:
- First_Author: last name only (e.g. "Mavroidis", "Dijkema", "Schilstra")
- RT_Technique: short form only — "3DCRT", "IMRT", "WBRT", "3DCRT WBRT", "VMAT", "SBRT"
- Tumour_Site: short form only — "H&N", "Brain", "Lung", "Prostate"

Respond ONLY with this JSON (add more cohort objects if needed):
""" + _PASS1_JSON + """

PAPER TEXT:
{text}"""


# ─── PASS 2: RESULTS ROWS ────────────────────────────────────────────────────

PASS2_SYSTEM = f"""You extract NTCP model result rows from radiotherapy papers into JSON.
Respond ONLY with valid JSON. No markdown. No text before or after.
IMPORTANT: If a value is not found in the paper, leave it as an empty string "". NEVER write "not specified", "not reported", "N/A", "unknown", or any placeholder — just use "".{_QA_PASS2_GUIDANCE}"""

PASS2_PROMPT = """Extract every NTCP model result from the paper text below.

COHORTS IN THIS PAPER:
{cohort_summary}

=== CRITICAL RULE 1: TIME POINTS ===
ONLY create a time-point row if the paper EXPLICITLY states a time point for that specific model result.
DO NOT invent time points. DO NOT assume wk 6 / 6m / 12m unless they are literally written next to those model parameters in the paper.
If no time point is mentioned for a result → leave Time_Endpoint empty "".
A time point in NTCP modeling means: when was toxicity assessed AFTER treatment ended (e.g. "1 month post-RT", "wk 6 post-RT").

=== CRITICAL RULE 2: ONE ROW PER MODEL ===
Each model type gets exactly ONE row per [cohort + structure + endpoint + time point].
NEVER duplicate a row just because you are unsure — pick the most specific values.
If a paper reports Lyman AND Seriality AND Critical Volume → that is 3 rows, not 9.

=== CRITICAL RULE 3: PARAMETERS BELONG TO SPECIFIC MODELS ===
Lyman model:          uses D50, m, n         — leave s and gamma EMPTY
LKB model:            uses D50, m, n         — leave s and gamma EMPTY
Seriality model:      uses D50, s, gamma     — leave m and n EMPTY
Critical Volume model:uses D50, gamma        — leave s, m, n EMPTY
Logistic model:       uses D50, gamma        — leave s, m, n EMPTY

NEVER put m or n into a Seriality row.
NEVER put s or gamma into a Lyman or LKB row.
If you see a value like "10^-4" or "3.8e-7" — that is the s parameter, belongs in Seriality rows ONLY.

=== CRITICAL RULE 4: DIFFERENT ENDPOINTS ===
If the same structure is assessed with TWO different scoring tools → TWO separate endpoints → TWO rows per model.
Example: "Xerostomia using Michigan score" and "Xerostomia using Bother score" are DIFFERENT endpoints.

=== CRITICAL RULE 5: D50 IS A PLAIN NUMBER ===
D50 must be a plain number in Gy with NO unit suffix.
Write "38" not "38 Gy". Write "24.9" not "24.9 Gy".

=== CRITICAL RULE 6: MODEL NAMES ===
Use EXACTLY these names, nothing else:
  "LKB"            (not "Lyman-Kutcher-Burman", not "LKB model")
  "Lyman"          (not "Lyman model", not "Lyman NTCP")
  "Seriality"      (not "Relative Seriality", not "RS", not "RS model")
  "Critical Volume"
  "Logistic"       (also for "multivariable/MV logistic")
  "Poisson"
  "Probit"
  "Log-logistic"

=== CRITICAL RULE 7: STRUCTURE NAME ===
Use the exact anatomical term from the paper.
If paper says "salivary glands" → write "Salivary glands", not "Parotid gland".
If paper says "parotid" → write "Parotid".
If paper says "lacrimal glands" → write "Lacrimal glands".

=== CRITICAL RULE 8: COHORT ASSIGNMENT ===
Each row must reference the correct cohort_id.
If N=157 (cohort 1) and N=64 (cohort 2) → create separate rows for each cohort.
Do NOT merge cohorts or sum N values.

=== CRITICAL RULE 9: STRUCTURE IS ALWAYS AN ORGAN ===
"Structure" MUST be an anatomical organ or tissue (e.g. "Parotid gland", "Rectum", "Lung", "Blood").
"Endpoint" MUST be the toxicity or complication name (e.g. "Xerostomia", "Bleeding", "Lymphopenia").
NEVER leave Structure empty if you can identify the organ from the paper.
NEVER put a toxicity or complication name into the Structure field.
NEVER put an organ/tissue name into the Endpoint field.

=== CRITICAL RULE 9b: THE GRADE NEVER GOES IN THE ENDPOINT ===
Papers write the toxicity and its grade as one phrase. SPLIT them:
  "Grade ≥ 2 xerostomia"          → Endpoint "Xerostomia",        Grade "≥2"
  "Rectal bleeding (grade II)"   → Endpoint "Rectal bleeding",  Grade "2"
  "G2 proctitis"                 → Endpoint "Proctitis",        Grade "2"
  "Esophagitis grade 2+"         → Endpoint "Esophagitis",      Grade "≥2"
  "Any grade ORN"                → Endpoint "ORN",              Grade "any"
Endpoint is the toxicity NAME ONLY — no "grade", no "G2", no "≥", no roman
numerals, no "+". Write Grade as a bare number ("2"), a range ("1-2"), or a
threshold ("≥2", "≥3"). If the paper never states a grade, leave Grade "".

=== CRITICAL RULE 10: ONLY CREATE ROWS WITH A FITTED PARAMETER ===
Only create a row if the paper explicitly reports at least ONE fitted NTCP parameter
— D50, γ50/gamma, m, n, or s — for that (Structure, Endpoint, Model).
D50 is preferred when reported, but a Seriality fit given as (s, γ) or a Lyman/LKB
fit given as (m, n) WITHOUT a D50 is still a valid row — do NOT drop it.
A row with none of these fitted parameters carries no model data — omit it entirely.

=== FIELD NOTES ===
- Time_Endpoint: the time point USED IN THE MODEL (e.g. "wk6", "6m", "2y"), only if stated.
- XX_axis: the dose metric on the model's x-axis (e.g. "mean dose", "EUD", "V30", "D2cc").
- Attach each confidence interval to ITS OWN parameter: a Lyman/LKB fit can report
  separate CIs for D50, m and n; a Seriality fit for D50, s and γ. Leave any CI
  you don't find as "".

=== OUTPUT ONE COMPACT ROW PER RESULT ===
Emit a SEPARATE row for EVERY (cohort, structure, endpoint, model) combination in
the paper — most papers yield SEVERAL rows, not one. In each row include ONLY the
fields you actually have a value for (always cohort_id, Structure, Endpoint, Model);
OMIT any field you would leave empty rather than padding the row with "". Keeping
rows short lets you report every result without running out of space.

Respond ONLY with JSON of this shape (fields shown are illustrative — include only
the ones you have values for, but always cohort_id/Structure/Endpoint/Model):
""" + _PASS2_JSON + """

PAPER TEXT:
{text}"""


# ─── PASS 3: PARAMETER RECOVERY FROM TABLES ONLY ────────────────────────────

PASS3_SYSTEM = f"""You recover NTCP model parameters from radiotherapy result tables into JSON.
Respond ONLY with valid JSON. No markdown. No text before or after.
IMPORTANT: If a value is not found in the tables, leave it as an empty string "". NEVER write "not specified", "not reported", "N/A", "unknown", or any placeholder — just use "".{_QA_PASS2_GUIDANCE}"""

PASS3_PROMPT = """Below are ONLY the result tables extracted from a radiotherapy paper.
Your single task: find every (Structure, Endpoint, Model) combination that has
numerical NTCP parameters (D50, m, n, s, gamma) and report them.

Rules (identical to the main extraction):
- Lyman / LKB rows use D50, m, n — leave s and gamma empty.
- Seriality rows use D50, s, gamma — leave m and n empty.
- Critical Volume / Logistic rows use D50, gamma — leave s, m, n empty.
- D50 is a plain number in Gy with NO unit suffix ("38", not "38 Gy").
- Model names must be EXACTLY one of: "LKB", "Lyman", "Seriality", "Critical Volume", "Logistic", "Poisson", "Probit", "Log-logistic".
- A value like "10^-4", "3.8e-7", "1.2·10⁻³" is an s parameter → Seriality only.
- One row per (Structure, Endpoint, Model). Do NOT invent rows that are not in the tables.
- If a field is not in the tables, leave it "".

=== STRUCTURE IS ALWAYS AN ORGAN ===
"Structure" MUST be an anatomical organ or tissue ("Parotid gland", "Rectum", "Lung").
"Endpoint" MUST be the toxicity or complication ("Xerostomia", "Bleeding", "Retinopathy").
NEVER put a toxicity or complication name into the Structure field.
Table headers often use a toxicity abbreviation where the organ belongs: "RION" is
radiation-induced optic neuropathy → Structure "Optic nerve", Endpoint "Optic
neuropathy". "RIRP" is radiation-induced retinopathy → Structure "Retina",
Endpoint "Retinopathy". Expand such abbreviations into the organ + toxicity pair.
If the table does not name the endpoint, leave Endpoint "" — do NOT guess one.
{known_rows}
Respond ONLY with this JSON:
{
  "rows": [
    {
      "Structure": "",
      "Endpoint": "",
      "Grade": "",
      "Model": "",
      "D50": "",
      "CI_95_low": "",
      "CI_95_high": "",
      "s": "",
      "gamma": "",
      "m": "",
      "n": "",
      "p_value": "",
      "AUC": "",
      "Fitting_method": ""
    }
  ]
}

TABLES:
{tables}"""


# ─── STRUCTURED-OUTPUT SCHEMAS (guided JSON decoding) ────────────────────────
# Forcing the model to emit JSON that matches these schemas is what stops the
# two failure modes we saw in the logs:
#   • Pass 3 returning prose with no "{" (→ "Expecting value: line 1 col 1")
#   • every call running away to the 4096-token cap
# The field lists (_PASS1_PAPER_FIELDS / _PASS1_COHORT_FIELDS / _PASS2_ROW_FIELDS
# / _PASS3_ROW_FIELDS) are GENERATED from SOURCE_MAP in the column-registry
# section above, so the schema, the prompt JSON templates, and the CSV columns
# are guaranteed to agree — there is nothing to keep in sync by hand here.


def _obj_schema(fields: list[str], required: list[str] | None = None) -> dict:
    """Grammar schema for one JSON object.

    `required` defaults to ALL fields (Pass 1's known-good behaviour). Pass 2/3
    rows pass a small discriminator-only list so the grammar lets the model emit
    COMPACT rows: with every field required, the model burns its whole token
    budget rendering one exhaustive row (mostly empty strings) then greedily
    closes the array — the "1 row per paper" symptom. Making non-key fields
    optional lets many short rows fit, and every listed field is still allowed."""
    return {
        "type": "object",
        "properties": {f: {"type": "string"} for f in fields},
        "required": fields if required is None else required,
        "additionalProperties": False,
    }


PASS1_SCHEMA = {
    "type": "object",
    "properties": {
        "paper": _obj_schema(_PASS1_PAPER_FIELDS),
        "cohorts": {"type": "array", "items": _obj_schema(_PASS1_COHORT_FIELDS)},
    },
    "required": ["paper", "cohorts"],
    "additionalProperties": False,
}
PASS2_SCHEMA = {
    "type": "object",
    "properties": {"rows": {"type": "array", "items": _obj_schema(
        _PASS2_ROW_FIELDS,
        required=["cohort_id", "Structure", "Endpoint", "Model"])}},
    "required": ["rows"],
    "additionalProperties": False,
}
PASS3_SCHEMA = {
    "type": "object",
    "properties": {"rows": {"type": "array", "items": _obj_schema(
        _PASS3_ROW_FIELDS,
        required=["Structure", "Endpoint", "Model"])}},
    "required": ["rows"],
    "additionalProperties": False,
}


# ─── API CALL ─────────────────────────────────────────────────────────────────

def call_model(backend: str, prompt: str, system: str, model: str,
               vllm_url: str, ollama_url: str, hf_cache: dict,
               schema: dict | None = None) -> dict:

    if backend == "vllm":
        try:
            import httpx
        except ImportError:
            print("  ✗ httpx not installed.", file=sys.stderr)
            sys.exit(1)
        # Mixtral/Mistral chat templates reject a standalone `system` role
        # ("Conversation roles must alternate user/assistant/..."); fold the
        # system prompt into the instruction, which is what these models were
        # instruction-tuned on anyway.
        content = f"{system}\n\n{prompt}"

        # Context-overflow guard. The model's context (MAX_MODEL_LEN) must hold
        # BOTH the prompt and the generated JSON. Cap the input by characters so
        # input + MAX_TOKENS always fits, trimming from the middle (keeps the
        # field guidance at the top and the JSON template at the end). We budget
        # ~2.0 chars/token: number/symbol-dense papers tokenise denser than prose.
        # The 3.0 then 2.5 estimates both under-counted — one 29.7k-token paper
        # (PMID_41634712) still blew past 32768 at 2.5 and got a hard 400 (0 rows
        # for that paper). 2.0 is the safe floor: even the densest papers we see
        # run ~2.4 chars/token, so budgeting at 2.0 guarantees the input stays
        # under (MAX_MODEL_LEN - MAX_TOKENS) with the 1024-token headroom intact.
        budget_chars = int((MAX_MODEL_LEN - MAX_TOKENS - 1024) * 2.0)
        if len(content) > budget_chars:
            head = int(budget_chars * 0.75)
            tail = budget_chars - head
            content = content[:head] + "\n\n...[truncated]...\n\n" + content[-tail:]

        # Root cause of the "0 rows for every paper" runs (jobs 402617 / 402642 /
        # 402671): with an unconstrained request, Mixtral-8x7B-AWQ under this vLLM
        # build greedily emits an unbounded run of whitespace and returns blank
        # content, so parse_json sees only the seed "{" and every pass (1, 2, 3)
        # yields 0 rows. Brace-seeding the reply did NOT stop it — the model just
        # emitted whitespace after the "{".
        #
        # Real fix: GRAMMAR-CONSTRAINED decoding. Pass the per-pass JSON schema in
        # the request's `structured_outputs` field; the grammar makes the model
        # physically unable to emit the whitespace runaway and guarantees a
        # complete, parseable object. The crucial companion setting — xgrammar's
        # `disable_any_whitespace` — is set globally by the server's
        # --structured-outputs-config flag (run_pipeline.sh) rather than per
        # request, so each call only needs to supply the schema. No brace-seed:
        # the grammar emits the opening "{".
        #
        # API note: `structured_outputs={"json": schema}` is the vLLM 0.18 field.
        # The old `guided_json` request field was removed in vLLM 0.12 — sending
        # it here is silently ignored, which reopens the whitespace runaway.
        #
        # ROOT-CAUSE FIX for the "0 rows for every paper" runs (jobs 402854 and
        # earlier): the schema marks every field `required`, so the model must
        # emit a value for the first field ("First_Author"). Under greedy
        # decoding (temperature=0.0) the AWQ-quantised Mixtral falls into a
        # degenerate loop and emits SPACES forever *inside that string value*
        # until it exhausts max_tokens. parse_json's .strip() then deletes the
        # whitespace run, leaving a truncated '{"paper": {"First_Author": "'
        # → "Unterminated string" → Pass 1 fails on every paper; Pass 2/3
        # degenerate the same way → 0 rows.
        #
        # The server's `disable_any_whitespace` does NOT stop this: it only
        # forbids *structural* whitespace between JSON tokens, not whitespace
        # inside a string literal (which is valid JSON, so the grammar allows
        # the endless run).
        #
        # NOTE ON DECODING PENALTIES (removed 2026-07-05): the whitespace/max_tokens
        # runaway above was specific to the AWQ-quantised Mixtral-8x7B. Once the
        # model was reverted to fp16 Mistral-7B-Instruct-v0.3, that loop was gone,
        # but the anti-runaway band-aids left behind — repetition_penalty=1.3 +
        # frequency_penalty=0.3 — actively HURT Mistral (job 403820): they demote
        # tokens the model legitimately needs to repeat, so while the grammar still
        # forced structurally-valid JSON, the string CONTENT came out garbled
        # ([object Object], prompt/field-name echoes, JSON fragments in cells). The
        # last known-good Mistral run (2026-06-07, 36 clean rows) used neither, so
        # both are dropped here. Decoding stays deterministic (temperature=0.0) and
        # the grammar still guarantees valid JSON. _warn_on_bad_completion below
        # still logs any max_tokens truncation so a regression stays diagnosable.
        payload = {
            "model": model,
            "prompt": f"[INST] {content} [/INST]",
            "max_tokens": MAX_TOKENS,
            "temperature": 0.0,
        }
        if schema is not None:
            payload["structured_outputs"] = {"json": schema}
        with httpx.Client(timeout=300) as client:
            resp = client.post(f"{vllm_url}/v1/completions", json=payload)
            resp.raise_for_status()
            body   = resp.json()
            choice = body["choices"][0]
            text   = choice.get("text", "")
            _warn_on_bad_completion(choice, body.get("usage"))
        return parse_json(text)

    elif backend == "ollama":
        try:
            import httpx
        except ImportError:
            print("  ✗ httpx not installed.", file=sys.stderr)
            sys.exit(1)
        payload = {
            "model":   model,
            "system":  system,
            "prompt":  prompt,
            "stream":  False,
            "options": {"temperature": 0.0, "num_predict": MAX_TOKENS,
                        "repeat_penalty": 1.1},
        }
        # Ollama structured outputs: pass the JSON schema (recent versions),
        # falling back to plain-JSON mode is handled server-side.
        if schema is not None:
            payload["format"] = schema
        with httpx.Client(timeout=300) as client:
            resp = client.post(f"{ollama_url}/api/generate", json=payload)
            resp.raise_for_status()
            return parse_json(resp.json()["response"])

    else:  # hf
        try:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer, pipeline
        except ImportError:
            print("  ✗ transformers/torch not installed.", file=sys.stderr)
            sys.exit(1)
        if model not in hf_cache:
            print(f"  → Loading {model}...")
            tok = AutoTokenizer.from_pretrained(model)
            mdl = AutoModelForCausalLM.from_pretrained(
                model,
                torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
                device_map="auto",
            )
            hf_cache[model] = pipeline(
                "text-generation", model=mdl, tokenizer=tok,
                max_new_tokens=4096, temperature=0.0,
                do_sample=False, return_full_text=False,
            )
        pipe = hf_cache[model]
        try:
            msgs = [
                {"role": "system", "content": system},
                {"role": "user",   "content": prompt},
            ]
            fmt = pipe.tokenizer.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=True
            )
            out = pipe(fmt)[0]["generated_text"]
        except Exception:
            out = pipe(f"{system}\n\n{prompt}")[0]["generated_text"]
        return parse_json(out)


# ─── TWO-PASS EXTRACTION ──────────────────────────────────────────────────────

def _d50_num(r: dict):
    """The D50 of a row as a float, or None when it has none or it is not numeric.

    Tolerates "38 Gy", "38,5" and "38.50" all meaning the same fit, and rounds to
    four decimals so two spellings of one fitted value collapse together.
    """
    raw = str(r.get("D50") or "").strip()
    if not raw:
        return None
    m = re.match(r"[-+]?\d*[.,]?\d+", raw.replace(" ", ""))
    if not m:
        return None
    try:
        return round(float(m.group(0).replace(",", ".")), 4)
    except ValueError:
        return None


def _d50_conflict(a: dict, b: dict) -> bool:
    """True when both rows state a numeric D50 and the two disagree.

    Two fits of the same model to the same organ and endpoint that report
    different doses are different fits, whatever their labels say, so they must
    never be merged into one row. Without this guard the merge keeps the first
    dose and silently discards the rest, because it only fills fields that are
    empty.
    """
    da, db = _d50_num(a), _d50_num(b)
    return da is not None and db is not None and da != db


def _row_key_loose(r: dict) -> tuple:
    """The label key without the grade. Used only as a fallback, when one of the
    two rows did not state a grade at all."""
    return (
        (r.get("Structure", "") or "").strip().lower(),
        (r.get("Endpoint", "")  or "").strip().lower(),
        (r.get("Model", "")     or "").strip().lower(),
    )


def _row_key(r: dict) -> tuple:
    """Identify a result by its labels, the toxicity grade included.

    The grade belongs in the key because a paper routinely fits one model to one
    organ and one endpoint at two severity thresholds. Table 2 of PMID_36591496 is
    the ordinary shape: four LKB fits of the same gastrointestinal toxicity that
    differ only by grade and by dose basis, with four different D50 values. Keyed
    without the grade, all four collapse onto one row and three of the four doses
    are lost in the merge, which is a large part of why an article the curator
    recorded as eight results came out of the pipeline as one.

    The grade is normalised first, so "grade 2", "G2" and "II" are one key.
    """
    return _row_key_loose(r) + (normalise_grade(r.get("Grade", "")).lower(),)


def _param_key(r: dict):
    """
    Identify a fitted result by its NUMBERS instead of its labels: (Model, D50).

    Pass 2 reads the prose, Pass 3 reads only the tables, so the two describe the
    same fit with whatever wording their own source used -- "Optic nerve" +
    "Optic neuropathy" against a table header reading "RION". _row_key then misses
    and the row is appended, which is where the duplicate lines in the CSV come
    from. D50 is the same fitted number in both, to four significant figures, so
    it identifies the result when the labels cannot.

    Returns None when there is nothing numeric to match on, so those rows fall
    back to label matching rather than colliding on an empty key.
    """
    model = (r.get("Model") or "").strip().lower()
    d50 = _d50_num(r)
    if not model or d50 is None:
        return None
    return (model, d50)


def _merge_pass3(pass2_rows: list[dict], pass3_rows: list[dict],
                 default_cohort_id: str) -> list[dict]:
    """
    Merge Pass 3 (tables-only) rows into Pass 2 rows.
    - If a Pass 3 row matches an existing Pass 2 row on
      (Structure, Endpoint, Model, Grade), fill only fields that are empty in
      Pass 2 (do NOT overwrite).
    - Failing that, match on the same labels WITHOUT the grade, but only when one
      of the two rows left the grade empty.
    - Failing that, match on (Model, D50) -- same fit, different wording.
    - If no match, append as a new row with the default cohort_id.

    No match of any kind is accepted when the two rows state DIFFERENT numeric
    D50 values. Two fits that disagree on the dose are two fits, and merging them
    keeps the first dose and drops the second, since the merge only fills empty
    fields. That silent loss is what turned four LKB fits of one endpoint into a
    single row in the 2026-08-25 run.

    The two fallbacks only consult keys that map to exactly ONE Pass 2 row: if an
    article really does report two results sharing a model and a D50, there is no
    way to tell which one the Pass 3 row belongs to, so it is appended and left
    for the curator rather than silently merged into an arbitrary pick.
    """
    index = {_row_key(r): r for r in pass2_rows}

    _by_loose = defaultdict(list)
    for r in pass2_rows:
        _by_loose[_row_key_loose(r)].append(r)
    loose_index = {k: v[0] for k, v in _by_loose.items() if len(v) == 1}

    _by_param = defaultdict(list)
    for r in pass2_rows:
        pk = _param_key(r)
        if pk is not None:
            _by_param[pk].append(r)
    param_index = {k: v[0] for k, v in _by_param.items() if len(v) == 1}

    added = 0
    filled = 0
    matched_by_param = 0
    matched_without_grade = 0
    kept_apart_by_d50 = 0
    for pr in pass3_rows or []:
        key = _row_key(pr)
        if not any(key):
            continue
        target = index.get(key)
        if target is not None and _d50_conflict(target, pr):
            target = None
            kept_apart_by_d50 += 1
        if target is None:
            # The grade is the field Pass 3 is most likely to leave empty, since a
            # table often carries it in a column header rather than in the row. So
            # fall back to the labels without it, but only when at most one side
            # named a grade: if both named one they already disagree, and two
            # different grades are two different results.
            cand = loose_index.get(_row_key_loose(pr))
            both_graded = (normalise_grade(pr.get("Grade", ""))
                           and normalise_grade(cand.get("Grade", "")) if cand else False)
            if cand is not None and not both_graded and not _d50_conflict(cand, pr):
                target = cand
                matched_without_grade += 1
        if target is None:
            pk = _param_key(pr)
            if pk is not None:
                cand = param_index.get(pk)
                if cand is not None:
                    target = cand
                    matched_by_param += 1
        if target is not None:
            # Fill-only-if-empty, so Pass 2's prose-derived Structure/Endpoint
            # survive: they are the naming the curated database expects, and the
            # table's abbreviation must not overwrite them.
            for k, v in pr.items():
                if v and not str(target.get(k, "") or "").strip():
                    target[k] = v
                    filled += 1
        else:
            new = dict(pr)
            new.setdefault("cohort_id", default_cohort_id)
            pass2_rows.append(new)
            index[key] = new
            # A loose key that now covers two rows can no longer identify either
            # of them, so it is withdrawn rather than left pointing at the first.
            lk = _row_key_loose(new)
            _by_loose[lk].append(new)
            if len(_by_loose[lk]) > 1:
                loose_index.pop(lk, None)
            else:
                loose_index[lk] = new
            pk = _param_key(new)
            if pk is not None and pk not in _by_param:
                param_index[pk] = new
            added += 1
    if added or filled:
        extras = []
        if matched_without_grade:
            extras.append(f"{matched_without_grade} matched without the grade")
        if matched_by_param:
            extras.append(f"{matched_by_param} matched by (Model, D50)")
        if kept_apart_by_d50:
            extras.append(f"{kept_apart_by_d50} kept apart by a differing D50")
        print(f"    Pass 3.1: +{added} new row(s), filled {filled} empty field(s)"
              + (", " + ", ".join(extras) if extras else ""))
    return pass2_rows


def extract_two_pass(text: str, backend: str, model: str,
                     vllm_url: str, ollama_url: str, hf_cache: dict,
                     tables_str: str = "") -> dict:

    # ── Pass 1 ─────────────────────────────────────────────────────────────
    # Graceful failure: if Pass 1 dies we keep going with empty metadata so
    # Pass 2 and Pass 3 still have a chance to produce useful rows.
    print("    Pass 1")
    p1: dict = {"paper": {}, "cohorts": [{}]}
    try:
        p1 = call_model(
            backend,
            PASS1_PROMPT.replace("{text}", text),
            PASS1_SYSTEM, model, vllm_url, ollama_url, hf_cache,
            schema=PASS1_SCHEMA,
        )
    except Exception as e:
        msg = str(e).replace("\n", " ")[:140]
        print(f"    ⚠ Pass 1 failed ({type(e).__name__}: {msg}); "
              f"continuing with empty metadata", file=sys.stderr)
        p1 = {"paper": {}, "cohorts": [{}]}

    cohorts = p1.get("cohorts", [{}]) or [{}]
    cohort_lines = []
    for c in cohorts:
        line = (
            f"  cohort_id={c.get('cohort_id','1')}: "
            f"N={c.get('N_Patients','?')}, "
            f"RT={c.get('RT_Technique','?')}, "
            f"Tumour={c.get('Tumour_Site','?')}, "
            f"Dose={c.get('Dose_Range') or c.get('Dose_Total','?')}, "
            f"Age={c.get('Age_Range','?')}"
        )
        cohort_lines.append(line)
    cohort_summary = "\n".join(cohort_lines) if cohort_lines else "  cohort_id=1 (single cohort)"
    default_cohort_id = str(cohorts[0].get("cohort_id", "1")) if cohorts else "1"

    # ── Pass 2 ─────────────────────────────────────────────────────────────
    # Graceful failure: if Pass 2 dies (JSON parse error from truncated
    # output, context overflow, etc.) we keep going so Pass 3 (tables-only)
    # can still rescue something.
    print("    Pass 2")
    rows: list[dict] = []
    try:
        p2 = call_model(
            backend,
            PASS2_PROMPT.replace("{text}", text).replace("{cohort_summary}", cohort_summary),
            PASS2_SYSTEM, model, vllm_url, ollama_url, hf_cache,
            schema=PASS2_SCHEMA,
        )
        rows = p2.get("rows", []) or []
    except Exception as e:
        msg = str(e).replace("\n", " ")[:140]
        print(f"    ⚠ Pass 2 failed ({type(e).__name__}: {msg}); "
              f"will rely on Pass 3 (tables-only) for rows", file=sys.stderr)
        rows = []

    print(f"    Pass 2: {len(rows)} row(s) from model")

    # Sanitize: LLM sometimes returns lists instead of strings for fields
    for r in rows:
        for k, v in r.items():
            if isinstance(v, list):
                r[k] = ", ".join(str(x) for x in v if x)
            elif v is not None and not isinstance(v, str):
                r[k] = str(v)

    # Normalize model and structure names BEFORE Pass 3 merge so deduplication works correctly
    for r in rows:
        if r.get("Model"):
            r["Model"] = normalise(r["Model"], MODEL_NAME_MAP)
        if r.get("Structure"):
            r["Structure"] = normalise(r["Structure"], STRUCTURE_NAME_MAP)

    # Fix B: detect Structure/Endpoint column-shift (Mistral-7B puts organ in Endpoint)
    _anatomical_keys = set(STRUCTURE_NAME_MAP.keys())
    _shifted = 0
    for r in rows:
        struct   = (r.get("Structure") or "").strip()
        endpoint = (r.get("Endpoint")  or "").strip()
        if not struct and endpoint and endpoint.lower() in _anatomical_keys:
            r["Structure"] = normalise(endpoint, STRUCTURE_NAME_MAP)
            r["Endpoint"]  = ""
            _shifted += 1
    if _shifted:
        print(f"    Fixed {_shifted} column-shift(s): organ moved from Endpoint → Structure")

    # Fix E: the grade belongs in the Grade column, not baked into the
    # endpoint name. "Grade ≥ 2 xerostomia" → Endpoint "Xerostomia", Grade "≥2".
    # Done before the Pass 3 merge so dedup keys ("Xerostomia") line up.
    _regraded = sum(1 for r in rows if fix_grade_endpoint(r))
    if _regraded:
        print(f"    Fixed {_regraded} endpoint(s): grade moved from Endpoint → Grade")

    # Pass 3: tables-only parameter recovery (Fix 5)
    if tables_str and tables_str.strip():
        print("    Pass 3")
        try:
            # Prime Pass 3 with the naming Pass 2 already committed to. Pass 3 sees
            # a strict SUBSET of Pass 2's input (build_article_text hands Pass 2 the
            # prose *and* the complete tables), so what it lacks is not information
            # but the vocabulary the prose supplied -- the reason it writes "RION"
            # where Pass 2 wrote "Optic nerve". A few hundred characters of labels
            # costs nothing against the context budget, unlike re-sending the prose.
            # The grade is listed too, because the merge keys on it: a table row
            # that repeats a result already extracted has to repeat its grade as
            # well, or the two are treated as separate results and the paper ends
            # up with a duplicate.
            _seen = []
            for r in rows:
                label = " | ".join((r.get(f) or "").strip()
                                   for f in ("Structure", "Endpoint", "Grade", "Model"))
                if label.strip(" |") and label not in _seen:
                    _seen.append(label)
            known_rows = ""
            if _seen:
                known_rows = (
                    "\n=== ALREADY EXTRACTED FROM THIS PAPER ===\n"
                    "Structure | Endpoint | Grade | Model\n"
                    + "\n".join(f"  {s}" for s in _seen[:40])
                    + "\nIf a table row is one of these results, reuse that EXACT "
                      "Structure, Endpoint and Grade wording. Only write a new name "
                      "for a result that is not listed above. A table row that "
                      "differs from one of these ONLY by its grade, or only by its "
                      "fitted dose, is a DIFFERENT result and must be reported.\n")

            p3 = call_model(
                backend,
                PASS3_PROMPT.replace("{tables}", tables_str)
                            .replace("{known_rows}", known_rows),
                PASS3_SYSTEM, model, vllm_url, ollama_url, hf_cache,
                schema=PASS3_SCHEMA,
            )
            # Normalize Pass 3 model and structure names too before merging
            p3_rows = p3.get("rows", []) or []
            print(f"    Pass 3: {len(p3_rows)} row(s) from tables")
            for r in p3_rows:
                if r.get("Model"):
                    r["Model"] = normalise(r["Model"], MODEL_NAME_MAP)
                if r.get("Structure"):
                    r["Structure"] = normalise(r["Structure"], STRUCTURE_NAME_MAP)
                fix_grade_endpoint(r)
            rows = _merge_pass3(rows, p3_rows, default_cohort_id)
        except Exception as e:
            print(f"    ⚠ Pass 3 failed ({e}); keeping Pass 2 rows only")
    else:
        print("    Pass 3: skipped (no tables extracted)")

    # Fix D: whitelist known model names — drop anything not in the canonical set
    _VALID_MODELS = {"lkb", "lyman", "seriality", "critical volume", "logistic",
                     "poisson", "probit", "log-logistic"}
    before = len(rows)
    # Surface WHICH names are being discarded so we can tell a genuine non-NTCP
    # row (correctly dropped) from a model-name variant that just needs adding to
    # MODEL_NAME_MAP (wrongly dropped). Without this the drop count alone can't
    # distinguish "found nothing useful" from "found rows but threw them away".
    _dropped_names = sorted({
        (r.get("Model") or "").strip() or "<empty>"
        for r in rows
        if (r.get("Model") or "").strip().lower() not in _VALID_MODELS
    })
    rows = [r for r in rows if (r.get("Model") or "").strip().lower() in _VALID_MODELS]
    dropped = before - len(rows)
    if dropped:
        print(f"    Dropped {dropped} row(s) with unrecognized model names: {_dropped_names}")

    # Fix A: drop rows with no numerical NTCP parameters — these are skeleton noise
    _param_fields = ("D50", "s", "gamma", "m", "n", "k", "Veff")
    before = len(rows)
    rows = [r for r in rows if any(str(r.get(f) or "").strip() for f in _param_fields)]
    dropped = before - len(rows)
    if dropped:
        print(f"    Dropped {dropped} row(s) with no extracted numerical parameters")

    return {
        "paper":   p1.get("paper", {}),
        "cohorts": cohorts,
        "rows":    rows,
    }


# ─── POST-PROCESSING — fix common model mistakes ─────────────────────────────

def fix_row(r: dict) -> dict:
    """
    Apply rule-based corrections to catch common Mistral mistakes:
    - Move s-looking values from n to s in Seriality rows
    - Clear m/n from Seriality rows
    - Clear s/gamma from LKB/Lyman rows
    - Strip units from D50
    """
    model = r.get("Model", "").lower()

    # Fix D50 units
    r["D50"] = strip_unit(r.get("D50", ""))

    if "seriality" in model or "critical" in model:
        # These models must NOT have m or n
        # But if n looks like an s value (e.g. "10-4"), move it to s
        n_val = r.get("n", "")
        if n_val and is_s_value(n_val) and not r.get("s", ""):
            r["s"] = n_val
        r["m"] = ""
        r["n"] = ""

    if "lkb" in model or "lyman" in model:
        # These models must NOT have s or gamma
        r["s"]     = ""
        r["gamma"] = ""

    return r


# ─── FLATTEN TO CSV ───────────────────────────────────────────────────────────

def flatten(filename: str, extracted: dict) -> list[dict]:
    """
    Flatten extracted data into CSV rows keyed by CSV_COLUMNS.

    Fully driven by SOURCE_MAP (the column registry): every data-bearing column
    pulls its value from the mapped model field(s); unmapped columns stay empty.
    Parameters (D50/s/γ/m/n/k) and their per-parameter CIs get the special
    model-aware handling below. Placeholder strings ("N/A", …) are cleaned and
    the Gy unit is stripped from D50 as before.
    """
    p       = extracted.get("paper", {}) or {}
    cohorts = {str(c.get("cohort_id", "1")): c for c in extracted.get("cohorts", [{}])}
    out = []

    for r in extracted.get("rows", []):
        cid   = str(r.get("cohort_id", "1"))
        c     = cohorts.get(cid, next(iter(cohorts.values()), {}) if cohorts else {})
        model = normalise(r.get("Model", ""), MODEL_NAME_MAP)
        src   = {"r": r, "c": c, "p": p}

        row = {col: "" for col in CSV_COLUMNS}
        row["Article"] = filename

        # Generic field columns: first non-empty source, then default, then transform.
        for col in CSV_COLUMNS:
            spec = SOURCE_MAP.get(col)
            if spec is None or spec.kind != "field":
                continue
            val = ""
            for scope, key in spec.sources:
                got = clean_placeholder(src[scope].get(key))
                if got:
                    val = got
                    break
            if not val and spec.default:
                val = spec.default
            if val and spec.transform:
                val = spec.transform(val)
            row[col] = val

        # Parameters — clean, strip units, enforce model→parameter rules.
        D50 = strip_unit_clean(r.get("D50"))
        s   = normalise_s(clean_placeholder(r.get("s")))
        g   = clean_placeholder(r.get("gamma"))
        m   = clean_placeholder(r.get("m"))
        n   = clean_placeholder(r.get("n"))
        k   = clean_placeholder(r.get("k"))
        ml  = model.lower()
        if "lkb" in ml or "lyman" in ml:
            s, g = "", ""           # Lyman/LKB: D50, m, n only
        elif "seriality" in ml:
            m, n = "", ""           # Seriality: D50, s, γ only
        elif "critical" in ml or "logistic" in ml:
            m, n, s = "", "", ""    # Critical Volume / Logistic: D50, γ only
        for col, val in (("D50", D50), ("s", s), ("γ", g),
                         ("m", m), ("n", n), ("k", k)):
            if col in row:
                row[col] = val

        _route_cis(r, row)
        out.append(row)

    return out


# ─── QA ───────────────────────────────────────────────────────────────────────

def run_qa(results: list[dict], reference_path: str = ""):
    print("\n── QA Report ────────────────────────────────────────────────")

    total = len(results)
    print(f"\n  Total rows extracted: {total}")

    print("\n  Rows by paper:")
    by_article: dict[str, int] = {}
    for r in results:
        a = r.get("Article", "unknown")
        by_article[a] = by_article.get(a, 0) + 1
    for article, count in sorted(by_article.items()):
        print(f"    {article:<50} {count} row(s)")

    print("\n  Rows by model:")
    by_model: dict[str, int] = {}
    for r in results:
        m = r.get("Model", "—")
        by_model[m] = by_model.get(m, 0) + 1
    for model, count in sorted(by_model.items(), key=lambda x: -x[1]):
        print(f"    {model:<25} {count} row(s)")

    print("\n  Rows by RT technique:")
    by_rt: dict[str, int] = {}
    for r in results:
        rt = r.get("RT technique", "—")
        by_rt[rt] = by_rt.get(rt, 0) + 1
    for rt, count in sorted(by_rt.items(), key=lambda x: -x[1]):
        print(f"    {rt:<25} {count} row(s)")

    print("\n  Field coverage:")
    check_fields = [
        "Structure", "Endpoint", "Grade", "Guideline", "Model",
        "Nº de Patients (N)", "Tumour Site", "RT technique",
        "D50", "s", "γ", "m", "n",
        "p", "AUC", "Fitting method",
        "Institution", "Date TT", "First Author", "Year",
        "D50 95%CI lower limit", "D50 95%CI upper limit",
        "Dose /fraction /Gy", "Energy /MV or MeV",
    ]
    # Fix key name
    check_fields = [f if f != "Nº de Patients (N)" else "Nº of Patients (N)" for f in check_fields]
    for f in check_fields:
        filled = sum(1 for r in results if str(r.get(f, "")).strip())
        pct    = round(filled / total * 100) if total else 0
        bar    = "█" * (pct // 10) + "░" * (10 - pct // 10)
        flag   = "  ⚠" if pct < 50 else ""
        print(f"    {f:<35} {bar}  {pct}%{flag}")

    print("\n  Parameter consistency check:")
    for r in results:
        model = r.get("Model", "").lower()
        art   = r.get("Article", "")
        d50   = r.get("D50", "")
        errs  = []
        if ("lkb" in model or "lyman" in model):
            if r.get("s", ""):
                errs.append(f"s={r['s']} should be empty for {r['Model']}")
            if r.get("γ", ""):
                errs.append(f"gamma={r['γ']} should be empty for {r['Model']}")
        if "seriality" in model:
            if r.get("m", ""):
                errs.append(f"m={r['m']} should be empty for Seriality")
            if r.get("n", ""):
                errs.append(f"n={r['n']} should be empty for Seriality")
        if "critical" in model:
            if r.get("m", ""):
                errs.append(f"m={r['m']} should be empty for Critical Volume")
            if r.get("n", ""):
                errs.append(f"n={r['n']} should be empty for Critical Volume")
            if r.get("s", ""):
                errs.append(f"s={r['s']} should be empty for Critical Volume")
        if errs:
            print(f"    ⚠ {art} D50={d50} Model={r.get('Model','')}: {', '.join(errs)}")
    print("    (no output = all parameters consistent)")

    print("\n  D50 sanity check:")
    d50_issues = []
    for r in results:
        raw = r.get("D50", "")
        if not raw:
            continue
        try:
            val = float(str(raw).split()[0].replace(",", "."))
            if val <= 0 or val > 120:
                d50_issues.append(
                    f"    ⚠ D50={val} [{r.get('Article','')} | "
                    f"{r.get('Structure','')} | {r.get('Model','')}]"
                )
        except Exception:
            d50_issues.append(
                f"    ⚠ Non-numeric D50={raw!r} [{r.get('Article','')} | "
                f"{r.get('Structure','')} | {r.get('Model','')}]"
            )
    if d50_issues:
        for issue in d50_issues:
            print(issue)
    else:
        print("    ✓ All D50 values look reasonable")

    if reference_path and Path(reference_path).exists():
        print(f"\n  Reference comparison: {reference_path}")
        with open(reference_path, encoding="utf-8-sig") as f:
            ref_rows = list(csv.DictReader(f))

        compare_fields = [
            "Structure", "Endpoint", "Model", "D50",
            "s", "γ", "m", "n", "p", "AUC",
            "Nº of Patients (N)", "RT technique",
            "Grade", "Guideline", "Fitting method",
        ]
        matched   = 0
        unmatched = []

        for ref in ref_rows:
            ref_article = ref.get("Article", "")
            ref_d50     = strip_unit(ref.get("D50", "").strip())
            ref_model   = ref.get("Model", "").strip().lower()

            found = None
            for res in results:
                same_article = ref_article in res.get("Article", "")
                same_d50     = ref_d50 == strip_unit(str(res.get("D50", "")).strip())
                same_model   = ref_model in res.get("Model", "").lower()
                if same_article and same_d50 and same_model:
                    found = res
                    break

            if not found:
                unmatched.append(
                    f"    ✗ NOT FOUND: {ref_article} | D50={ref_d50} | Model={ref.get('Model','')}"
                )
                continue

            matched += 1
            for f in compare_fields:
                ref_val = ref.get(f, "").strip()
                res_val = strip_unit(str(found.get(f, "")).strip())
                if ref_val and not res_val:
                    print(f"    ⚠ MISSING [{f}] {ref_article} D50={ref_d50}: expected={ref_val!r}")
                elif ref_val and res_val and ref_val != res_val:
                    try:
                        rv = float(res_val.split()[0].replace(",", "."))
                        ev = float(ref_val.split()[0].replace(",", "."))
                        if abs(rv - ev) > 1.5:
                            print(
                                f"    ✗ DIFFERS [{f}] D50={ref_d50} "
                                f"Model={ref.get('Model','')}: "
                                f"expected={ref_val!r} got={res_val!r}"
                            )
                    except Exception:
                        if f not in ("Title", "Journal reference", "URL", "Endpoint description"):
                            print(
                                f"    ~ DIFFERS [{f}] D50={ref_d50}: "
                                f"expected={ref_val!r} got={res_val!r}"
                            )

        print(f"\n    Matched {matched}/{len(ref_rows)} reference rows")
        if unmatched:
            print("    Missing rows:")
            for u in unmatched:
                print(u)
        else:
            print("    ✓ All reference rows found")

    print()