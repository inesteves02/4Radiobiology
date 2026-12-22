# 4Radiobiology Pipeline

The literature pipeline that feeds the [4Radiobiology](https://4radiobiology.rd.ciencias.ulisboa.pt) database of NTCP/TCP dose-response models. It:

1. searches PubMed for papers that report dose-response models, and scores each one on its title and abstract
2. downloads the full text of the accepted papers
3. uses a language model (Mistral-7B-Instruct-v0.3, served by vLLM on a GPU) to extract the model parameters
4. evaluates the extraction
5. writes an **import-ready workbook** in the exact layout of the database's `DB.xlsx`

The pipeline **never writes to the database**. A curator reviews its workbook first. The reviewed workbook is then imported by the companion project **4radiobiology-platform**, which holds the website and database.

> **This repository is public.** API keys, email addresses and cluster paths are left **empty** on purpose. Fill them in on your own machine only, and never commit them. See [Configuration](#4-configuration-values-you-must-fill-in). Article full texts are never committed either, because they are copyrighted.

## Contents

1. [How it works](#1-how-it-works)
2. [Repository layout](#2-repository-layout)
3. [What you need](#3-what-you-need)
4. [Configuration: values you must fill in](#4-configuration-values-you-must-fill-in)
5. [Setup](#5-setup)
6. [Run the pipeline](#6-run-the-pipeline)
7. [Outputs](#7-outputs)
8. [Review the output (curator)](#8-review-the-output-curator)
9. [After a run](#9-after-a-run)
10. [Teach the pipeline a new model](#10-teach-the-pipeline-a-new-model)
11. [Command reference](#11-command-reference)
12. [Troubleshooting](#12-troubleshooting)
13. [Copyright and security](#13-copyright-and-security)

---

## 1. How it works

```
 PubMed search ──► score title + abstract (article_classification.py)
                        │ accepted articles
                        ▼
          articles/  ◄── full text: PubMed Central XML, Europe PMC, Elsevier API
             │       ◄── PDFs you add by hand (paywalled papers you are entitled to)
             ▼
   text + tables (+ figure OCR, Table Transformer for PDFs)
             │
             ▼
   extraction with Mistral-7B on vLLM (GPU)
             │
             ▼
   results/results_<time>.csv                (only this run's rows)
   results/results_<time>_db_format.xlsx     (WHOLE base database + this run's new rows)
             │
             ▼  a curator reviews and corrects it
   reviewed DB.xlsx ──► imported by 4radiobiology-platform ──► website
```

Author, title, journal, year and DOI are resolved from each article's PMID, never taken from the model.

---

## 2. Repository layout

| Path | What it is |
|---|---|
| `main_pipeline.py` | Runs everything: search and download, text preparation, extraction, bibliography, import-ready workbook, evaluations. |
| `run_pipeline.sh` | SLURM job: starts vLLM on two GPUs, waits until it answers, runs the pipeline, stops vLLM. |
| `download_model.sh` | One-time download of the Mistral-7B and Table Transformer weights (for a cluster login node). |
| `requirements.txt` | The Python packages, with the version ranges known to work ([5.1](#51-python-environment)). |
| `article_classification/article_classification.py` | PubMed query, scoring, full-text download, and a retry for missing full text. |
| `article_classification/include_dois.txt` | DOIs to force in, one per line. |
| `article_classification/exclude_dois.txt` | DOIs to keep out, one per line. |
| `article_classification/adopt_pdfs.py` | Identifies PDFs you downloaded by hand and renames them `PMID_<n>.pdf`. |
| `article_classification/article_classification.csv` | Register of every accepted article: score, signals, full-text source, file names. |
| `article_classification/seen_pmids.txt`, `last_run.txt` | Memory of which PMIDs were already scored, and when the last search ran. |
| `articles/` | Full texts: `PMID_<n>.xml` with figures in `PMID_<n>_img/`, or `PMID_<n>.pdf`. **Not committed** (copyright). |
| `article_data_processing/xml_extraction/`, `pdf_extraction/` | Turn XML or PDF into text and tables (OCR, Table Transformer). |
| `article_data_processing/data_extraction/data_extraction.py` | Prompts, model back-end settings, name normalisation, extraction passes. |
| `article_data_processing/bibliography.py` | Bibliographic fields from the PMID. |
| `article_data_processing/results_to_db_format.py` | Builds the import-ready workbook and its `Issues` sheet. Can be run by hand. |
| `article_data_processing/data_extraction/evaluation/DB.xlsx` | **Base and reference workbook.** The output copies its rows, and the accuracy evaluation compares against it. Keep it in sync with the live `DB.xlsx` ([6.1](#61-before-every-run-sync-the-base-workbook)). |
| `article_data_processing/data_extraction/evaluation/*.py` | Reference-based and reference-free evaluations. |
| `article_data_processing/training-data/` | Column list (`Column_Variables.xlsx`) and field guidance used in the prompts. |
| `results/` | Outputs of each run. **Not committed** (it contains the articles' text). |
| `logs/` | Cluster job and vLLM logs. Not committed. |

**State already in the repository.** `article_classification.csv`, `seen_pmids.txt` and the include/exclude lists record what earlier runs processed. `articles/` starts empty because full texts are not published. So a new run fetches and processes only **new** papers. To re-process an older article, put its file in `articles/` (see [6.2](#62-choose-which-articles-go-in)), or delete its row from `article_classification.csv` so it is fetched again.

---

## 3. What you need

### Hardware

- **Extraction step:** Linux and an NVIDIA GPU with 24 GB of memory or more, or two smaller GPUs. vLLM does not run on Windows or macOS. The original setup was a SLURM cluster with two A30 GPUs.
- **Everything else** (search, download, PDF handling, review): any computer with Python.

### Software

- Python 3.10 or newer
- The Python packages in [5.1](#51-python-environment)
- Optional: the **Tesseract OCR** program, to read text in figure images
- On the GPU machine: **vLLM** (written for the vLLM 0.18 command-line flags)

### Accounts (create your own)

| Account | Needed for |
|---|---|
| Hugging Face account that has accepted the terms of `mistralai/Mistral-7B-Instruct-v0.3` | Downloading the model weights (the model is "gated") |
| NCBI account and its free API key, plus your email address | PubMed searches. NCBI requires the email of the person running the queries; the key raises the rate limit. |
| Elsevier developer API key (optional), with institutional entitlement | Full text of Elsevier journals (IJROBP, Radiotherapy & Oncology, …). Entitlement only works from the university network or with an institutional token. |
| A GPU cluster account (optional) | Running the extraction on a cluster instead of your own GPU machine |

---

## 4. Configuration: values you must fill in

These fields are **empty** in the repository:

| File | Field | What to put there | Required? |
|---|---|---|---|
| `article_classification/article_classification.py` (CONFIG block at the top) | `EMAIL` | Your email address | **Yes**, before any PubMed query |
| same file | `NCBI_API_KEY` | Your NCBI API key | Recommended |
| `article_classification/adopt_pdfs.py` | `EMAIL`, `NCBI_API_KEY` | Same values | Yes, if you use `adopt_pdfs.py` |
| `article_data_processing/bibliography.py` | `EMAIL`, `NCBI_API_KEY` | Same values | **Yes** (every run looks up bibliographies) |
| Environment variable `ELSEVIER_API_KEY` | | Your Elsevier API key | Optional. Empty = the Elsevier route is skipped. |
| Environment variable `ELSEVIER_INSTTOKEN` | | Institutional token, if you have one | Optional |
| `run_pipeline.sh` (block at the top) | `HF_CACHE_DIR` | Persistent folder for the model weights (~20 GB free, not `/tmp`) | Yes, on a cluster |
| same block | `ENV_ACTIVATE` | Script that activates your Python environment, for example `$HOME/.venv/bin/activate`. Empty if `python` is already right. | Depends |
| same block | `PROJECT_ROOT` | This project's folder (`4radiobiology-pipeline/`) on the cluster. Empty = the folder you run `sbatch` from. | No |
| `run_pipeline.sh` `#SBATCH` lines | `--partition`, `--gres`, `--mem`, `--time`, optional `--nodelist` | What your cluster account may use (ask the cluster administrator) | Yes, on a cluster |
| `download_model.sh` (block at the top) | `HF_CACHE_DIR`, `ENV_ACTIVATE` | Same values as in `run_pipeline.sh` | Yes, on a cluster |

Set the Elsevier variables in your shell, or in `~/.bashrc` on a cluster (SLURM jobs inherit the environment you submit from):

```bash
export ELSEVIER_API_KEY=<your key>
export ELSEVIER_INSTTOKEN=<institutional token, if any>
```

The model back-end is set at the top of `article_data_processing/data_extraction/data_extraction.py`. It needs no secrets and works as it is: `BACKEND = "vllm"`, `MODEL = "mistralai/Mistral-7B-Instruct-v0.3"`, `VLLM_URL = "http://localhost:8001"`, `MAX_MODEL_LEN = 32768`.

**Keeping your values out of git.** This repository is public. After filling in the files, tell git to ignore your local edits to them:

```bash
git update-index --skip-worktree article_classification/article_classification.py \
    article_classification/adopt_pdfs.py article_data_processing/bibliography.py \
    run_pipeline.sh download_model.sh
```

Undo it with `--no-skip-worktree` when you need to commit a real code change to one of them, after blanking the values again. Before every commit, read `git diff --cached` and make sure no key, email or personal path appears.

---

## 5. Setup

### 5.1 Python environment

Do this on every machine that runs any pipeline step:

```bash
git clone <repository-url>
cd <repository-folder>/4radiobiology-pipeline     # every command in this README runs from here
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt       # vllm is installed on Linux only
```

[`requirements.txt`](requirements.txt) lists every package with the range of versions known to work. On the GPU machine, use Python 3.10 to 3.13: vLLM 0.18 does not support 3.14. `vllm` is installed on Linux only. On a Linux machine that will not run the model server, you can delete that line before installing.

What each package is for:

| Packages | Purpose |
|---|---|
| `requests`, `biopython` | PubMed and full-text download |
| `httpx` | Talking to the model server |
| `openpyxl`, `pandas`, `numpy` | Spreadsheets and evaluation |
| `pymupdf`, `pdfplumber` | PDF text |
| `pytesseract`, `pillow` | Figure OCR |
| `torch`, `transformers`, `timm` | Table Transformer, which finds tables in PDFs |
| `vllm` | The model server (GPU machine only) |

Install the **Tesseract OCR program** too: `sudo apt install tesseract-ocr` on Ubuntu/Debian, or the Windows installer from the Tesseract project. Without it the pipeline still runs, but skips figure OCR and prints a warning.

Then fill in the values in [section 4](#4-configuration-values-you-must-fill-in).

### 5.2 Download the model weights

Do this once per machine or cluster. Log in first, because the model is gated:

```bash
huggingface-cli login            # newer versions: hf auth login
export HF_HOME=<folder with ~20 GB free that survives reboots>
huggingface-cli download mistralai/Mistral-7B-Instruct-v0.3     # newer: hf download …
huggingface-cli download microsoft/table-transformer-detection
huggingface-cli download microsoft/table-transformer-structure-recognition
```

On a cluster whose compute nodes have no internet, fill in the top of `download_model.sh` and run it **on the login node** (not with `sbatch`):

```bash
bash download_model.sh
```

### 5.3 Start the model server

The extraction step sends each article to a vLLM server on `http://localhost:8001`.

**Option A, SLURM cluster.** Nothing to start by hand: `run_pipeline.sh` starts vLLM, runs the pipeline and stops vLLM. Fill in its settings ([section 4](#4-configuration-values-you-must-fill-in)) and keep the `.sh` files with Linux (LF) line endings; `.gitattributes` enforces this. A file saved with Windows line endings fails in `sbatch` with a "DOS line breaks" error.

**Option B, your own Linux machine with an NVIDIA GPU.** Start the server in one terminal and leave it running:

```bash
source .venv/bin/activate
export HF_HOME=<your model cache>
python -m vllm.entrypoints.openai.api_server \
    --model mistralai/Mistral-7B-Instruct-v0.3 \
    --port 8001 \
    --max-model-len 32768 \
    --structured-outputs-config '{"backend": "xgrammar", "disable_any_whitespace": true}' \
    --gpu-memory-utilization 0.90 \
    --enforce-eager
# with two GPUs add:  --tensor-parallel-size 2
# GPUs without NVLink may hang at start-up; then also:  export NCCL_P2P_DISABLE=1
```

It is ready when `curl http://localhost:8001/v1/models` answers. Start-up takes from a few minutes to over half an hour on slow network storage.

**Remote GPU.** You can run vLLM on a remote GPU machine and the pipeline on your own computer, through an SSH tunnel: `ssh -N -L 8001:localhost:8001 <user>@<gpu-host>`.

**Other back-ends.** `data_extraction.py` also has `ollama` and plain Hugging Face (`hf`) back-ends, selected by `BACKEND`. They were not used in the evaluated runs, so treat their output with extra care.

---

## 6. Run the pipeline

### 6.1 Before every run: sync the base workbook

The output workbook is **cumulative**: it copies every row of the base workbook `article_data_processing/data_extraction/evaluation/DB.xlsx`, then appends the new rows. If the base is older than the live database, the output lacks every correction made since, and importing it would undo them.

So before each run, copy the current live `DB.xlsx` over the base. The 4radiobiology-platform project sits next to this folder in the repository, so from this folder:

```bash
cp ../4radiobiology-platform/data/DB.xlsx article_data_processing/data_extraction/evaluation/DB.xlsx
```

Commit that file. You can also point a single run at another file with `python main_pipeline.py --manual-db <path to DB.xlsx>`.

### 6.2 Choose which articles go in

**Automatic search.** The PubMed query, the publication-year window and the scoring rules are in `article_classification/article_classification.py`:

- `YEAR_FROM` / `YEAR_TO`: the window searched (currently 2025 to 2026). **Raise `YEAR_TO` at the start of each new year**, or new papers are never found.
- `MIN_CONFIDENCE_SCORE = 10`: articles scoring below this on title and abstract are dropped. Changing it, the query or the scoring patterns changes how many papers are found, and how much review work follows.
- The search is incremental. Every PMID ever scored is stored in `seen_pmids.txt` and is not scored again. To reconsider an article, remove its PMID from that file, or force it in.

**Force a paper in.** Add its DOI, one per line, to `article_classification/include_dois.txt`. It is then analysed whatever its score, year or history, and marked `FORCED (manual include)` in the register. A DOI that is already in `article_classification.csv` is not processed again; delete its row from that CSV to re-analyse it.

**Keep a paper out.** Add its DOI to `article_classification/exclude_dois.txt`.

**Papers without free full text.** The pipeline tries, in order:

1. PubMed Central
2. Europe PMC
3. the Elsevier API, for `10.1016/…` DOIs when a key is set

Every run retries papers that still have no full text. `article_classification.csv` shows `fulltext_source=none` for those. For each one **you are entitled to read**:

1. Download the PDF from the publisher (through the university network or library) and save it in `articles/`.
2. Let the helper identify it and rename it to `PMID_<number>.pdf`. Run it once to preview, then again with `--apply`:

   ```bash
   python article_classification/adopt_pdfs.py
   python article_classification/adopt_pdfs.py --apply
   ```

   A PDF without a PMID in its name is still processed, but gets no bibliography lookup and may duplicate an article that already has XML. When both `PMID_<n>.xml` and `PMID_<n>.pdf` exist, the XML is used.

**Every run processes every file in `articles/`**, not only the new ones. That is intended: rows identical to records already in the base are skipped automatically. To stop processing an article, remove its files from `articles/`.

### 6.3 Run it

**Option A, SLURM cluster.** From the `4radiobiology-pipeline` folder:

```bash
sbatch run_pipeline.sh               # prints "Submitted batch job <jobid>"
squeue -u $USER                      # is it queued or running?
tail -f logs/combined_<jobid>.txt    # follow progress; Ctrl+C stops watching, not the job
```

**Option B, your own GPU machine** (vLLM already running, as in [5.3](#53-start-the-model-server)):

```bash
source .venv/bin/activate
python main_pipeline.py
```

**If the GPU machine has no internet**, run the search and download on a machine that has it, copy `articles/` and `article_classification/` across, and skip that step on the GPU machine:

```bash
python article_classification/article_classification.py      # on the machine with internet
rsync -av articles article_classification <user>@<gpu-host>:<path>/4radiobiology-pipeline/   # or scp -r
python main_pipeline.py --skip-classification                  # on the GPU machine
```

How long it takes: a cluster run of 76 articles on two A30 GPUs took about 67 minutes, of which about 15 minutes were vLLM start-up.

### 6.4 Options

`main_pipeline.py`:

| Option | Effect |
|---|---|
| `--skip-classification` | Do not search PubMed or download; process what is already in `articles/`. |
| `--manual-db <path>` | Use another base/reference workbook ([6.1](#61-before-every-run-sync-the-base-workbook)). An empty string skips the accuracy evaluation. |
| `--no-ocr` | Skip figure OCR. Faster, but the model gets less information. |
| `--max-chars <n>` | Characters of each article sent to the model (default 50 000). On overflow it retries automatically with half, then a quarter. |
| `--no-db-format` | Do not write the import-ready workbook. |
| `--no-qa` | Skip the QA summary printed at the end. |
| `--keep-llm-bibliography` | Keep the model's author/title/journal/year/DOI instead of resolving them from the PMID. Debugging only. |

`article_classification/article_classification.py` can also run on its own:

- `--backfill-only`: only retry articles without full text
- `--no-backfill`: skip that retry

`article_data_processing/results_to_db_format.py` rebuilds the import-ready workbook from a results CSV by hand. Run it with `--help` to see the options: `--results`, `--base`, `--out`, `--normalize`, `--raw`.

---

## 7. Outputs

All outputs carry the run's timestamp: `<time>` = `YYYYMMDD_HHMMSS`. `results/` is not committed, so copy outputs from the GPU machine with `scp` or `rsync`.

| File | What it is | Who uses it |
|---|---|---|
| `results/results_<time>_db_format.xlsx` | **The file to review and import.** The whole base database (untouched) followed by this run's new rows, in the exact 163-column layout of `DB.xlsx`. Extra sheets: `Provenance`, `Issues`, `README`. | Curator |
| `results/results_<time>.csv` | This run's rows only, flat (116 columns). Opens correctly in Excel (UTF-8 with BOM). | Checking, evaluation |
| `results/converted_text/<article>.txt` | The exact text and tables the model saw for each article. | Checking a value against its source |
| `results/evaluation/data_extraction_evaluation_<time>.xlsx` | Accuracy against the curated database, for papers the curators had already entered. | Judging extraction quality |
| `results/evaluation/reference_free_evaluation_<time>.xlsx` | For every row: is each value found in the source text ("groundedness"), and is the record internally consistent ("validity")? | Deciding what to check first |
| `article_classification/article_classification.csv` | Register of every accepted article. | Finding papers that still need a PDF |
| `logs/combined_<jobid>.txt`, `logs/vllm_<jobid>.log` | Cluster job log and model-server log. | Troubleshooting |

At the end of the log, the pipeline prints a summary such as `333 rows = 204 already in DB.xlsx + 129 new`, and the number of **blocking issues**.

---

## 8. Review the output (curator)

The language model is a helper, not an authority. In the last evaluated run, about 77% of extracted values could be found in the source text: some values are wrong and some are missing. **Every new row must be checked before it goes on the site.**

Open `results_<time>_db_format.xlsx` and save a copy under a new name, for example `DB_reviewed_<date>.xlsx`, so the original output stays untouched for audit.

1. **Read the `README` sheet.** It names the source CSV and the base workbook, and says which rows are old and which are new. Old rows come first; new rows start right after them.
2. **Work through the `Issues` sheet.** Each line names a row, a column, a severity and an issue code. Fix every line with severity `error`, or delete its row. Lines marked `error (fixed)` or `warning (fixed)` need no action: the script already repaired them, and shows the value before and after.

   | Issue code | Severity | What to do |
   |---|---|---|
   | `missing_structure` | error | Fill column B (Structure) or delete the row. Rows without a structure are not imported. |
   | `column_never_filled` | error | The pipeline never fills column O (`TYPE`: `OAR` or `Target`) or column EP (`PAPER nb`). Fill them for the new rows, following the existing rows. |
   | `duplicate_row` | error | Two rows of the same article share model and D50. Keep the most complete one. |
   | `doi_collision` | error | Several articles claim the same DOI. Find the right one in `Provenance` and correct the others. |
   | `unit_mismatch`, `wrong_field` | error | A value in the wrong unit or column (for example a dose in the follow-up field). Correct it against the paper. |
   | `missing_required` | warning | An identity field (endpoint, model…) is empty. Fill it or delete the row. |
   | `unit_in_value`, `high_fraction_count` | warning | Check the value against the paper. |
   | `paper_already_in_database` | warning | The paper is already in the database, but this row differs from its existing rows. Decide: a genuinely new fit (keep) or the same fit worded differently (delete). |
   | `already_in_database` | skipped | Identical to an existing record, so it was not appended. No action. |
   | `mm_to_cm`, `split_unit`, `strip_unit`, `total_to_weekly` | fixed | Automatic repairs. Glance at them; normally no action. |

3. **Check every new row against its paper.** Use the `Provenance` sheet (row → PMID and source file), and open the paper or `converted_text/<article>.txt`. Check at least:
   - structure, endpoint and grade, and model name
   - every parameter (D50, m, n, s, γ, k) and its confidence limits
   - number of patients, dose and fractionation
4. **Use the same spelling as existing rows** for Structure (column B), Endpoint (column C) and Model (column BS). Any other difference ("Parotid" and "Parotids") becomes two separate filter options on the website. Model names must be ones the database importer knows.
5. **Copy the QC formulas down.** Columns EW to FE hold the curators' cross-check formulas. They are empty on new rows, and hold only values on old rows, because a copied sheet cannot keep formulas.
6. **Remove the rows you reject.** Delete the whole row, so no blank rows remain inside the data.
7. **Keep the structure intact:**
   - `DataToBeImported` must stay the **first** sheet.
   - Row 1 is the header; data starts in row 2; no empty rows in between.
   - Do not insert, delete or reorder columns. Columns are read by position. Column A holds the source PMID; that is expected.

---

## 9. After a run

1. **Hand over the reviewed workbook.** It is a complete `DB.xlsx`. In the 4radiobiology-platform project it replaces `data/DB.xlsx` and is imported, tested locally first and then on production. That project's README describes the import.
2. **Update the base here** once the reviewed workbook is live: copy the new live `DB.xlsx` back over `article_data_processing/data_extraction/evaluation/DB.xlsx` ([6.1](#61-before-every-run-sync-the-base-workbook)).
3. **Commit the run's state**, so the next run continues where this one stopped:
   - `article_classification/seen_pmids.txt`. Without it, the next run re-scores everything.
   - `article_classification/article_classification.csv`
   - `article_classification/last_run.txt`
   - the include and exclude lists
   - the updated base `DB.xlsx`
4. **Do not commit** `articles/` or `results/`. `.gitignore` keeps them out. Keep them on the machine that ran the pipeline, or in private storage, and copy them with `scp`/`rsync` when needed.

---

## 10. Teach the pipeline a new model

Rows whose model name the pipeline does not recognise are dropped. The log lists them as `Dropped N row(s) with unrecognized model names: [...]`. To accept a new model, edit `article_data_processing/data_extraction/data_extraction.py`:

1. Add its spellings to `MODEL_NAME_MAP` (near the top of the file). Each one maps a spelling the model may write to the canonical name.
2. Add the canonical name, in lower case, to `_VALID_MODELS` (around line 2000).

The database side must know the model too. In the 4radiobiology-platform project, that means its importer's `MODEL_DEFS`, the model description page and the curve formula.

---

## 11. Command reference

```bash
python article_classification/article_classification.py    # search + download only
python article_classification/adopt_pdfs.py [--apply]      # identify and rename hand-added PDFs
python main_pipeline.py                                    # full run (model server must be up)
python main_pipeline.py --skip-classification              # extraction only, on what is in articles/
bash download_model.sh                                     # one-time model download (cluster login node)
sbatch run_pipeline.sh                                     # full run on a SLURM cluster
curl http://localhost:8001/v1/models                       # is the model server up?
```

---

## 12. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| NCBI errors or warnings about a missing email | `EMAIL` is empty in one of the files in [section 4](#4-configuration-values-you-must-fill-in). |
| `ERROR: HF_CACHE_DIR is empty` | Fill in the settings block at the top of `run_pipeline.sh` / `download_model.sh`. |
| `Classification module unavailable (missing Bio.Entrez/requests)` | Install the packages: `python -m pip install -r requirements.txt` ([5.1](#51-python-environment)). |
| `Classification step failed: …` and the run continues | No internet, or a PubMed error. The run processes what is already in `articles/`. Run the search on its own ([6.3](#63-run-it)). |
| `401` when downloading the model | Log in to Hugging Face, and accept the model's terms on its page. |
| `huggingface-cli: command not found` | Newer `huggingface_hub` versions call it `hf` (`hf auth login`, `hf download`). |
| `ERROR: Model weights not found in HF cache` (cluster) | Run `bash download_model.sh` on the login node first, with the same `HF_CACHE_DIR` as `run_pipeline.sh`. |
| `vLLM process died before becoming ready` | Read the last lines of `logs/vllm_<jobid>.log`. Usual causes: not enough free GPU memory (another user on the GPU), or a vLLM version with different flags (run `python -m vllm.entrypoints.openai.api_server --help`). |
| vLLM hangs at start-up with two GPUs | Set `NCCL_P2P_DISABLE=1` (already set in `run_pipeline.sh`). |
| `Connection refused` to `localhost:8001` | The model server is not running, or not ready yet ([5.3](#53-start-the-model-server)). |
| The SLURM job fails at once, with no log file | The `logs/` folder is missing, or you ran `sbatch` from another folder. Run it from the `4radiobiology-pipeline` folder. |
| `sbatch: … DOS line breaks` | The `.sh` file was saved with Windows line endings. Convert it: `dos2unix run_pipeline.sh`. |
| `N PDF(s) carry no PMID in the filename` | Run `adopt_pdfs.py --apply` ([6.2](#62-choose-which-articles-go-in)). |
| `pytesseract/Pillow not installed — skipping figure OCR` | Install the packages and the Tesseract program ([5.1](#51-python-environment)). |
| `Dropped N row(s) with unrecognized model names: [...]` | Normal for non-NTCP results. If a real model is listed, add its spelling ([section 10](#10-teach-the-pipeline-a-new-model)). |
| `DB-format export failed` / `'DataToBeImported' sheet not found` | The base workbook is not a `DB.xlsx` ([6.1](#61-before-every-run-sync-the-base-workbook)). |
| A run reports good scores but extracted 0 rows | Check `Extracted OK` in the summary and the `Hard errors` list; that run's CSV holds only a header. |
| The output lacks recent corrections | The base workbook was not synced before the run ([6.1](#61-before-every-run-sync-the-base-workbook)). |

---

## 13. Copyright and security

- **Articles are copyrighted.** Only download papers you are entitled to read. Never commit `articles/` or `results/` (`results/converted_text/` holds the full text of each paper). `.gitignore` keeps both out; do not force-add them.
- **Never commit keys, emails or personal paths.** Use `skip-worktree` ([section 4](#4-configuration-values-you-must-fill-in)) and check `git diff --cached` before each commit. If a key is committed by mistake, revoke it and create a new one at once. Removing it in a later commit does not remove it from the history.
- **Git remotes must not contain tokens.** Check with `git remote -v`; a URL like `https://<user>:<token>@github.com/…` exposes the token. Use Git Credential Manager or SSH keys.
