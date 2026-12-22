# 4Radiobiology Maintainer Guide (summary)

The essentials for whoever maintains 4Radiobiology. Every detail, step and troubleshooting table is in the full guide, **[MAINTAINER_GUIDE.docx](MAINTAINER_GUIDE.docx)** (Word, in this folder). GitHub cannot preview Word files: download it to read it.

| | |
|---|---|
| Live site | <https://4radiobiology.rd.ciencias.ulisboa.pt> |
| Repository | <https://github.com/inesteves02/4Radiobiology> (both projects) |
| Full guide | [MAINTAINER_GUIDE.docx](MAINTAINER_GUIDE.docx) |
| Last reviewed | 20 December 2026 |

> **Warning:** This repository is **public**. Passwords, API keys, emails and production host names are left empty on purpose. Fill them in on your machine only and never commit them ([5.3](#53-settings-you-must-fill-in)).

Text marked **TODO:** is information the repository does not contain. Ask the previous maintainer or your supervisor.

## Contents

1. [What 4Radiobiology is](#1-what-4radiobiology-is)
2. [How the projects fit together](#2-how-the-projects-fit-together)
3. [Five rules that protect the live site](#3-five-rules-that-protect-the-live-site)
4. [Before the next pipeline run](#4-before-the-next-pipeline-run)
5. [Quick setup](#5-quick-setup)
6. [Workflows](#6-workflows)
7. [Requirements at a glance](#7-requirements-at-a-glance)
8. [Known issues and gaps](#8-known-issues-and-gaps)
9. [Where to find more](#9-where-to-find-more)

## 1. What 4Radiobiology is

An open online library of **radiobiological dose-response models** (mostly NTCP models) taken from the radiotherapy literature. Visitors filter models by organ, endpoint, model type and more, compare their dose-response curves, read each study's details and export a CSV.

The repository holds two projects:

| Folder | What it is | Runs on |
|---|---|---|
| [`4radiobiology-platform/`](4radiobiology-platform/) | The curated data (`data/DB.xlsx`, 235 records; glossary CSV), the MariaDB import scripts and the PHP website | Windows + XAMPP (local), FCUL servers (live) |
| [`4radiobiology-pipeline/`](4radiobiology-pipeline/) | Finds new papers on PubMed, extracts model parameters with a language model (Mistral-7B on vLLM) and prepares them for a curator | Linux with an NVIDIA GPU |
| [`docs/images/`](docs/images/) | The diagrams of both guides, with their Mermaid sources in [`docs/images/src/`](docs/images/src/) | — |

## 2. How the projects fit together

![Figure 1. System architecture of 4Radiobiology](docs/images/01-system-architecture.svg)

*Figure 1. System architecture: the pipeline, the curator, the platform, production and the external services they use.*

The two projects share **no code and no network connection**. They are joined by files that people copy. The pipeline writes an import-ready workbook. A curator reviews it in Excel, and the result becomes the platform's `data/DB.xlsx`. The platform's scripts import that workbook into a local test database, then into production, which the website reads on every request.

![Figure 2. Data lifecycle from a paper to the website](docs/images/02-data-lifecycle.svg)

*Figure 2. Data lifecycle: how a published model travels from PubMed to the website, and who is responsible at each stage.*

Stage 1 is automatic; stages 2 and 3 are done by people. After every change, `DB.xlsx` must also be copied back into the pipeline (the dotted arrow), or the next pipeline output starts from an old copy.

> **Note:** The pipeline **never writes to the database**. A curator always reviews its output first.

## 3. Five rules that protect the live site

1. **The import replaces everything.** `bddDistance.py` empties 21 tables and refills them from `data/DB.xlsx`. Never import a file that holds only new rows.
2. **Columns are read by position.** Never insert, delete or move a column in `DB.xlsx`; values would land in the wrong fields and the import would still "succeed".
3. **Test locally, back up, then publish.** Import and check locally first; back up production before every production import; keep a dated copy of `DB.xlsx`.
4. **Keep the pipeline's base workbook in sync** with the platform's `data/DB.xlsx`.
5. **Never commit secrets.**

## 4. Before the next pipeline run

> **Warning:** Two things must be fixed first.
>
> 1. **`YEAR_TO = 2026`** in `article_classification.py`. From January 2027 new papers are never found. Raise it to the current year.
> 2. **The base workbook is out of date.** The pipeline's copy has 204 rows; the live `DB.xlsx` has 235. Importing the next output as it stands would delete 31 live records. Copy the live file across ([Workflow A](#61-workflow-a-add-new-literature-with-the-pipeline), step 1).

**TODO:** where the previous maintainer keeps the existing `articles/` and `results/` folders. They are never committed (copyright), so a fresh clone has none.

## 5. Quick setup

Full step-by-step instructions, with checks: Word guide, section 6. Each project lists its Python packages in a `requirements.txt` file.

### 5.1 Platform (Windows)

Install XAMPP 8.2 to `C:\xampp`, Python 3.10+ and Git. Start **MySQL** in the XAMPP Control Panel, then from `4radiobiology-platform/`:

```powershell
python -m pip install -r requirements.txt     # keeps pandas below 3, which the importer needs
C:\xampp\mysql\bin\mysql.exe -u root -e "ALTER USER 'root'@'localhost' IDENTIFIED BY 'root'; FLUSH PRIVILEGES;"
C:\xampp\mysql\bin\mysql.exe -u root -proot -e "CREATE DATABASE db_4radbl CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;"
C:\xampp\mysql\bin\mysql.exe -u root -proot db_4radbl -e "source db/schema.sql"
C:\xampp\mysql\bin\mysql.exe -u root -proot db_4radbl -e "source db/to_utf8mb4.sql"
python scripts/bddDistance.py --local
python scripts/import_glossary.py --local
python scripts/test_transforms.py              # ends with "ALL PASSED"
```

> **Warning:** If loading `db/schema.sql` fails with `Unknown collation: 'utf8mb4_uca1400_ai_ci'`, replace every `utf8mb4_uca1400_ai_ci` in that file with `utf8mb4_general_ci`, re-create the database and try again. XAMPP's MariaDB 10.4 does not know that collation.

To serve the site, link `web/` into Apache's folder (PowerShell **as Administrator**), start **Apache**, and open <http://localhost/4radbl/index.php>:

```powershell
New-Item -ItemType SymbolicLink -Path C:\xampp\htdocs\4radbl -Target <path>\4Radiobiology\4radiobiology-platform\web
```

### 5.2 Pipeline (Linux with an NVIDIA GPU)

From `4radiobiology-pipeline/`:

```bash
python3 -m venv .venv && source .venv/bin/activate # Python 3.10 to 3.13 (vLLM 0.18)
python -m pip install -r requirements.txt          # includes vLLM 0.18, on Linux only
huggingface-cli login                              # the Mistral model is gated: accept its terms first
bash download_model.sh                             # one-time download (~15 GB); fill in its settings first
python main_pipeline.py --help                     # check: every module imports
```

On a SLURM cluster, `sbatch run_pipeline.sh` starts vLLM, runs the pipeline and stops vLLM. On your own GPU machine, start vLLM yourself on port 8001 (command in the Word guide, 6.3) and run `python main_pipeline.py`.

### 5.3 Settings you must fill in

| File | Settings |
|---|---|
| `article_classification/article_classification.py`, `article_classification/adopt_pdfs.py`, `article_data_processing/bibliography.py` (pipeline) | `EMAIL` (required by NCBI), `NCBI_API_KEY` |
| `run_pipeline.sh`, `download_model.sh` (pipeline) | `HF_CACHE_DIR`, `ENV_ACTIVATE`, `PROJECT_ROOT`, the `#SBATCH` lines |
| Environment variables (optional) | `ELSEVIER_API_KEY`, `ELSEVIER_INSTTOKEN` |
| `scripts/db_config.py` (platform) | `PROD` host, user, password (from the site owner) |
| `web/includes/db.php` (platform) | Production values: **only in the copy on the web server** |

Then hide your local edits from git, for example from `4radiobiology-platform/`:

```bash
git update-index --skip-worktree scripts/db_config.py web/includes/db.php
```

## 6. Workflows

Each workflow is drawn below. The Word guide (section 8) has every step in detail.

### 6.1 Workflow A: add new literature with the pipeline

![Figure 9. Workflow A, adding new literature with the pipeline](docs/images/09-workflow-new-literature.svg)

*Figure 9. Workflow A: the full loop from a pipeline run to the live site, steps A1 to A9.*

Sync the base workbook, choose the articles, run the pipeline, have the curator review its workbook, then import, publish and commit. Finally, copy the new `DB.xlsx` back into the pipeline and commit the pipeline's state (`seen_pmids.txt`, `article_classification.csv`, `last_run.txt`).

```bash
# 1. from the repository root: sync the base workbook
cp 4radiobiology-platform/data/DB.xlsx \
   4radiobiology-pipeline/article_data_processing/data_extraction/evaluation/DB.xlsx

# 2. from 4radiobiology-pipeline/: identify PDFs you downloaded by hand (preview, then rename)
python article_classification/adopt_pdfs.py
python article_classification/adopt_pdfs.py --apply

# 3. run, on a SLURM cluster ...
sbatch run_pipeline.sh
# ... or on your own GPU machine, with vLLM already running
python main_pipeline.py
```

The file to review is `results/results_<time>_db_format.xlsx`: the whole base workbook plus this run's new rows, with `Provenance`, `Issues` and `README` sheets.

### 6.2 Workflow B: review the pipeline workbook

![Figure 10. Workflow B, curator review of the pipeline workbook](docs/images/10-workflow-curator-review.svg)

*Figure 10. Workflow B: how a curator turns the pipeline's workbook into a reviewed `DB.xlsx`.*

Save a copy of the workbook, work through its `Issues` sheet, and check every new row against its paper (the `Provenance` sheet says which). Use the spellings already in the data, fill `TYPE` (column O) and `PAPER nb` (EP), and copy the QC formulas (EW to FE) down. Delete rejected rows completely and never add, remove or move columns.

> **Warning:** The language model is a helper, not an authority. In the last evaluated run only about 77 % of extracted values could be found in the source text.

### 6.3 Workflow C: add or correct records by hand

![Figure 11. Workflow C, adding or correcting records by hand](docs/images/11-workflow-manual-edit.svg)

*Figure 11. Workflow C: editing `DB.xlsx` directly, for one paper or one correction.*

Keep a dated copy (`data/DB_before_<YYYY-MM-DD>.xlsx`), edit `data/DB.xlsx`, then from `4radiobiology-platform/`:

```powershell
python scripts/bddDistance.py --local
python scripts/validate_import.py --local
```

Check the local site, publish (Workflow G), commit, and copy `DB.xlsx` into the pipeline.

### 6.4 Workflow D: update the glossary

![Figure 12. Workflow D, updating the glossary](docs/images/12-workflow-glossary.svg)

*Figure 12. Workflow D: from the glossary CSV to the live glossary page.*

Edit `data/Glossario_total_bcf.csv` and save it as **CSV UTF-8 (Comma delimited)**; plain "CSV" corrupts Greek letters. Then run `python scripts/import_glossary.py --local`, check `glossary.php`, publish with `--prod`, and commit the CSV and `db/glossary.sql`.

### 6.5 Workflow E: change website content or code

![Figure 13. Workflow E, changing website files](docs/images/13-workflow-website-change.svg)

*Figure 13. Workflow E: edit, test locally, commit, then upload only the changed files.*

Edit files in `web/` (model texts and equations are in `web/includes/model_descriptions.php`), test on <http://localhost/4radbl/>, commit, then upload only the changed files by SFTP. Never upload `includes/db.php`, `scripts/`, `data/` or `db/`.

### 6.6 Workflow F: add a new model type

![Figure 14. Workflow F, adding a new model type](docs/images/14-workflow-new-model.svg)

*Figure 14. Workflow F: every file that must learn about a new model type.*

A new model name must be added to:
- `MODEL_DEFS` in `scripts/bddDistance.py`, for its parameters
- `web/includes/model_descriptions.php`, for its page
- the `switch` in `makeResponseFunction()` of `web/assets/js/filter_results.js`, for its curve (otherwise the Poisson curve is used)

If the pipeline should extract it, also add it to `MODEL_NAME_MAP` and `_VALID_MODELS` in `data_extraction.py`.

### 6.7 Workflow G: publish to production and roll back

![Figure 15. Workflow G, publishing to production and rolling back](docs/images/15-workflow-release-rollback.svg)

*Figure 15. Workflow G: releasing data or files to production, the checklist, and the rollback paths.*

Publish only after a local test and the **site owner's approval**. Connect to the FCUL VPN, back up production, import (you must type `prod` to confirm), validate, then click through the live site.

```powershell
C:\xampp\mysql\bin\mysqldump.exe -h <prod-host> -u <prod-user> -p --single-transaction --default-character-set=utf8mb4 db_4radbl --result-file=<backup-folder>\db_4radbl_prod_<YYYY-MM-DD>.sql
python scripts/bddDistance.py --prod
python scripts/validate_import.py --prod
```

To roll back data, restore that backup or re-import the dated copy of `DB.xlsx`. For website files, download the server's copies before uploading, and upload them again to undo.

## 7. Requirements at a glance

| | Pipeline | Platform |
|---|---|---|
| Machine | Linux with an NVIDIA GPU of 24 GB or more, or two smaller GPUs (used so far: 2 × A30 on a SLURM cluster); about 20 GB for model weights | Windows PC with XAMPP (**TODO:** no specification recorded) |
| Software | Python 3.10+ (3.10 to 3.13 on the GPU machine), vLLM 0.18, optional Tesseract OCR | XAMPP 8.2 (PHP 8.2, MariaDB 10.4), Python 3.10+ with pandas below 3 |
| Accounts | NCBI API key and email, Hugging Face (gated model), GPU access (**TODO:** confirm provider), optional Elsevier key | GitHub write access, FCUL VPN, production database and SFTP accounts (from the site owner) |
| Hardware devices | None: both projects are software only | None |

Python packages are listed, with the version ranges known to work, in [`4radiobiology-pipeline/requirements.txt`](4radiobiology-pipeline/requirements.txt) and [`4radiobiology-platform/requirements.txt`](4radiobiology-platform/requirements.txt). Install them from the project's folder with `python -m pip install -r requirements.txt`. What each package is for is in the project READMEs and the Word guide, section 5.

## 8. Known issues and gaps

| Issue | What to do |
|---|---|
| `YEAR_TO = 2026`; base workbook out of sync | See [section 4](#4-before-the-next-pipeline-run) |
| 89 of 160 registered articles have no full text | Add PDFs by hand with `adopt_pdfs.py` |
| 12 of 16 model description pages are empty | Write them in `model_descriptions.php` |
| The pipeline extracts only 8 model families (not gLKB, Logit, Logit EUD…) | Extend `MODEL_NAME_MAP` and `_VALID_MODELS` |
| Home page statistics text is static and out of date | Update `web/index.php` |
| Some treatment-plan fields and 5 reference tables are never filled | **TODO:** decide with the supervisor whether they are needed |
| No pipeline tests, no CI; pandas 3 breaks the importer (`requirements.txt` keeps pandas below 3) | See the suggested next steps in the Word guide, 9.2 |

Troubleshooting tables are in the [pipeline README](4radiobiology-pipeline/README.md) and the [platform README](4radiobiology-platform/README.md).

## 9. Where to find more

| Topic | Where |
|---|---|
| Every module and script, outputs, the database, the website | Word guide, section 3 |
| Requirements, dependencies and versions | Word guide, sections 4 and 5; each project's `requirements.txt` |
| Full setup and every configuration value | Word guide, section 6 |
| Integration points and the contracts between the projects | Word guide, section 7 |
| Deployment and next steps | Word guide, section 9 |
| Reference detail and troubleshooting per project | [pipeline README](4radiobiology-pipeline/README.md), [platform README](4radiobiology-platform/README.md) |
| Diagram sources and how to re-render them | [`docs/images/README.md`](docs/images/README.md) |

> **Note:** The Word guide is the full reference. When something changes, update it first, then this summary if it is affected.
