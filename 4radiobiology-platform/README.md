# 4Radiobiology Platform

The website and database behind **4Radiobiology**, a curated collection of NTCP/TCP dose-response models from the radiotherapy literature.

Live site: <https://4radiobiology.rd.ciencias.ulisboa.pt>

This repository contains:

- the PHP website (`web/`)
- the curated data (`data/DB.xlsx` and the glossary CSV)
- the database structure (`db/`)
- the Python scripts that load the data into MySQL/MariaDB and check it (`scripts/`)

New records can be added by hand, or found and extracted from the literature by the companion project **4radiobiology-pipeline**, whose reviewed output is a complete `DB.xlsx` for this repository.

> **This repository is public.** The credentials in the code are left **empty** on purpose. Fill them in on your own machine and on the server only, and never commit them. See [Configuration](#4-configuration-values-you-must-fill-in).

## Contents

1. [How it works](#1-how-it-works)
2. [Repository layout](#2-repository-layout)
3. [What you need](#3-what-you-need)
4. [Configuration: values you must fill in](#4-configuration-values-you-must-fill-in)
5. [Local setup](#5-local-setup-windows)
6. [Update the model records (`DB.xlsx`)](#6-update-the-model-records-dbxlsx)
7. [Update the glossary](#7-update-the-glossary)
8. [Change website content or code](#8-change-website-content-or-code)
9. [Publish to the live site](#9-publish-to-the-live-site)
10. [Command reference](#10-command-reference)
11. [Troubleshooting](#11-troubleshooting)
12. [Security](#12-security)

---

## 1. How it works

```
data/DB.xlsx ──────────────► python scripts/bddDistance.py ───┐
                                                              ▼
                                                   MySQL/MariaDB db_4radbl ──► PHP pages in web/ ──► website
                                                              ▲
data/Glossario_total_bcf.csv ─► python scripts/import_glossary.py
```

- **Model records** come from `data/DB.xlsx`. These are studies, cohorts, model parameters, endpoints and treatment details. The importer **empties the tables and rebuilds them** from that workbook.
- **Glossary terms** come from `data/Glossario_total_bcf.csv`.
- **Model explanations, page text, filters and plots** live in the files under `web/`.
- The website queries the database on every request.

### What updates what

| You want to change | Edit this | Then run | Live site changes when |
|---|---|---|---|
| Model records | `data/DB.xlsx` | `scripts/bddDistance.py --prod` | Immediately after the import. No file upload. |
| Glossary terms | `data/Glossario_total_bcf.csv` | `scripts/import_glossary.py --prod` | Immediately after the import. No file upload. |
| Model explanations, equations, references | `web/includes/model_descriptions.php` | Nothing | After you upload the file. |
| Page text, layout, filters, plots, styles | Files in `web/` | Nothing | After you upload the files. |
| A new kind of model (new parameters) | `scripts/bddDistance.py`, `web/includes/model_descriptions.php`, `web/assets/js/filter_results.js` | `bddDistance.py` | After import and upload. |
| What search engines see | `web/sitemap.xml`, `web/robots.txt` | Nothing | After you upload the files. |

Endpoints, structures, tumour types and model names are **not** typed into the website anywhere. The importer builds those filter lists from whatever values appear in `DB.xlsx`.

### Five rules that protect the live site

1. **The import replaces everything.** `bddDistance.py` empties 21 tables and refills them from `data/DB.xlsx`. A row that is not in that workbook disappears from the site. Never import a file that holds only new rows. The `glossary` table is the exception: it has its own importer.
2. **Columns are read by position, not by name.** The importer reads the first sheet, skips row 1, and takes column B as the structure, column C as the endpoint, and so on. Inserting, deleting or moving one column shifts every value after it into the wrong database field, and the import still "succeeds".
3. **Always test locally first.** Then back up production, then import to production.
4. **Keep a dated copy** of `DB.xlsx` before replacing it.
5. **Never commit passwords, keys or production details.**

---

## 2. Repository layout

| Path | What it is |
|---|---|
| `web/` | The website. Its contents are what gets uploaded to the server. |
| `web/includes/db.php` | Database connection. It detects `localhost` and uses the local database; anywhere else it uses the production values (empty here, see [Configuration](#4-configuration-values-you-must-fill-in)). |
| `web/includes/model_descriptions.php` | Text, equations and references of each model page. |
| `web/assets/js/filter_results.js` | Model Comparison: filters, tables, plots (Chart.js), curve formulas, CSV export. |
| `data/DB.xlsx` | **The curated database.** The single source for every model record on the site. |
| `data/DB_before_<date>.xlsx` | Earlier versions, kept for rollback. |
| `data/DB_extracted_data(pipeline-lastUpdate).xlsx` | The unreviewed output of the last pipeline run, kept for reference. Not imported. |
| `data/4Radiobiology_ToImport_<date>.xlsx` | An earlier import file, kept for reference. |
| `data/Glossario_total_bcf.csv` | Glossary source (`Term, Definition, ReadMore, Visible`). |
| `db/schema.sql` | Table structure (no data). |
| `db/to_utf8mb4.sql` | Converts every table to `utf8mb4`. Safe to run more than once. |
| `db/glossary.sql` | Glossary table and data, generated from the CSV. |
| `scripts/bddDistance.py` | Imports `data/DB.xlsx`. Destructive, runs as one transaction. |
| `scripts/validate_import.py` | Read-only check of the database against `data/DB.xlsx`. |
| `scripts/import_glossary.py` | Imports the glossary CSV (`--local`, `--prod`, `--sql`). |
| `scripts/test_transforms.py` | Unit tests of the importer's data cleaning. Needs no database. |
| `scripts/db_config.py` | Local and production connection settings, and the `--local` / `--prod` switch. |
| `scripts/dump_schema.py` | Re-reads `db/schema.sql` from production (read-only). Rarely needed. |
| `requirements.txt` | The Python packages of the scripts, with the version ranges known to work ([5.1](#51-get-the-code-and-the-python-packages)). |

Some script messages and comments are in Portuguese or French.

---

## 3. What you need

### Software (Windows workstation)

| Software | Version known to work | Notes |
|---|---|---|
| **XAMPP** | 8.2.x (PHP 8.2, MariaDB 10.4) | Install to `C:\xampp`. Provides Apache, MariaDB (MySQL), PHP and phpMyAdmin. |
| **Python** | 3.10 or newer (3.12 tested) | Tick "Add python.exe to PATH" in the installer. |
| **Git** | any recent | Or GitHub Desktop. |
| **Excel** | any recent | To edit `DB.xlsx` and the glossary CSV. |
| **An SFTP/FTP client** | any | For example FileZilla *Client* or WinSCP, to upload website files. The FileZilla that ships with XAMPP is a server, not what you need. |

### Access to ask the site owner for

Only needed to change the **live** site. Local work needs none of it.

| Access | Needed for |
|---|---|
| Production database host, user and password for `db_4radbl` | Production imports, backups, checks |
| FCUL VPN account | Any connection to the production database, which only answers from inside the FCUL network |
| SFTP/FTP account for the web server, and the folder that holds the site | Uploading changed website files |
| Google Search Console (optional) | Checking how Google indexes the site |

---

## 4. Configuration: values you must fill in

These fields are **empty** in the repository. Fill them in only where you need them:

| File | Field | What to put there | When you need it |
|---|---|---|---|
| `scripts/db_config.py` | `PROD` → `host`, `user`, `password` | Production database connection (from the site owner) | Any script run with `--prod`, and `dump_schema.py` |
| `web/includes/db.php` | `$host`, `$username`, `$password` in the `else` (production) branch | The same production values | Only in the copy **on the web server** |

The local values are filled in already: host `127.0.0.1`, port `3306`, user `root`, password `root`, database `db_4radbl`. They are a local development login, used nowhere else. They are in `LOCAL` in `scripts/db_config.py` and in the `if ($isLocal)` branch of `web/includes/db.php`. Change them only if your local MySQL uses other values.

**Keeping the real values out of git.** This repository is public, so the filled-in files must never be committed:

- After filling them in, tell git to ignore your local edits to those two files:

  ```powershell
  git update-index --skip-worktree scripts/db_config.py web/includes/db.php
  ```

  Undo it with `--no-skip-worktree` when you need to commit a real code change to them, after blanking the values again.
- Before every commit, read `git diff --cached` and make sure no password, host or key appears.
- The `db.php` already on the web server holds the working values. Do not overwrite it ([section 9.2](#92-upload-changed-website-files)).

If a value was ever committed by mistake, ask the site owner to change that password. Deleting it in a later commit does not remove it from the history.

---

## 5. Local setup (Windows)

You do this once per computer. It gives you a private copy of the site and database to test against.

### 5.1 Get the code and the Python packages

```powershell
cd <your-projects-folder>
git clone <repository-url>
cd <repository-folder>\4radiobiology-platform     # every command in this README runs from here
python -m pip install -r requirements.txt
```

[`requirements.txt`](requirements.txt) lists the four packages (pandas, openpyxl, SQLAlchemy, PyMySQL) with the range of versions known to work. It keeps pandas **below version 3**, because `bddDistance.py` uses `DataFrame.applymap`, which pandas 3 removed.

### 5.2 Create the local database

1. Open the **XAMPP Control Panel** and click **Start** next to **MySQL**. It is ready when the row turns green and shows port 3306.
2. Set the local root password to `root`:

   ```powershell
   C:\xampp\mysql\bin\mysql.exe -u root -e "ALTER USER 'root'@'localhost' IDENTIFIED BY 'root'; FLUSH PRIVILEGES;"
   ```

3. Create the empty database:

   ```powershell
   C:\xampp\mysql\bin\mysql.exe -u root -proot -e "CREATE DATABASE db_4radbl CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;"
   ```

4. Load the table structure, then convert it to `utf8mb4`. **Do not skip the second command.** `db/schema.sql` still creates most tables as `latin1`, which cannot store Greek letters, en dashes or the "≥" in endpoint grades, so the first import would fail.

   ```powershell
   C:\xampp\mysql\bin\mysql.exe -u root -proot db_4radbl -e "source db/schema.sql"
   C:\xampp\mysql\bin\mysql.exe -u root -proot db_4radbl -e "source db/to_utf8mb4.sql"
   ```

   `-e "source …"` is used because PowerShell does not support `< file.sql`. You can also import the files in phpMyAdmin: <http://localhost/phpmyadmin> → `db_4radbl` → Import.

### 5.3 Load the data

```powershell
python scripts/bddDistance.py --local
python scripts/import_glossary.py --local
python scripts/validate_import.py --local
```

The import ends with `Import committed.` The validator should report matching counts and no orphan ids.

### 5.4 Serve the website locally

Apache serves whatever is in `C:\xampp\htdocs`. Link this repository's `web` folder into it, so your edits show up without copying files. Run PowerShell **as Administrator**:

```powershell
New-Item -ItemType SymbolicLink -Path C:\xampp\htdocs\4radbl -Target <path>\4radiobiology-platform\web
```

Start **Apache** in the XAMPP Control Panel and open <http://localhost/4radbl/index.php>.

Chart.js, MathJax and Font Awesome load from public CDNs, so the browser needs internet access even locally.

### 5.5 Check the setup

```powershell
python scripts/test_transforms.py          # unit tests of the import's data cleaning; no database needed
python scripts/validate_import.py --local   # compares the local database with data/DB.xlsx; read-only
```

Then click through the local site: Model Comparison filters, one plot, one "More Details" page, the glossary and the CSV export.

To look inside the database: `C:\xampp\mysql\bin\mysql.exe -u root -proot db_4radbl -e "SHOW TABLES;"`, or phpMyAdmin at <http://localhost/phpmyadmin>.

---

## 6. Update the model records (`DB.xlsx`)

### 6.1 Rules for editing `DB.xlsx`

- `DataToBeImported` must stay the **first** sheet. The importer reads the first sheet, whatever its name. Other sheets may follow it.
- Row 1 is the header and data starts in row 2. Do not leave empty rows in between.
- **Do not insert, delete or reorder columns.** Columns are read by position.
- Fill these columns on every row:

  | Column | Content |
  |---|---|
  | B | Structure. Rows without a structure are not imported. |
  | C | Endpoint |
  | O | `TYPE`: exactly `OAR` or `Target` |
  | BS | Model name: one the importer knows (see [8.2](#82-add-a-new-model-type)) |

- **Use the same spelling as existing rows** for structure, endpoint and model. The importer removes extra spaces and ignores capitals in endpoint and model names. Any other difference ("Parotid" and "Parotids") becomes two separate filter options on the site.
- Columns EW to FE hold the curators' cross-check formulas. Copy them down to new rows.
- Column A may hold the source PMID; that is expected.

### 6.2 Add or correct records

1. Save a dated copy first: copy `data/DB.xlsx` to `data/DB_before_<YYYY-MM-DD>.xlsx`.
2. Edit the cell, or add rows at the end of `DataToBeImported`, following 6.1.
3. Import and check locally (Start MySQL and Apache in XAMPP first):

   ```powershell
   python scripts/bddDistance.py --local
   python scripts/validate_import.py --local
   ```

4. Open <http://localhost/4radbl/design3.php> and check:
   - the new structures, endpoints and models appear in the filters
   - a new record's plot looks right
   - its "More Details" page shows the right study
   - the CSV export contains it
5. Publish ([section 9](#9-publish-to-the-live-site)) and commit `data/DB.xlsx` with the dated copy.

### 6.3 Records from the 4radiobiology-pipeline project

The pipeline writes `results/results_<time>_db_format.xlsx`. That file holds the **whole** database (the rows of its base workbook) followed by the new rows, in the exact layout of `DB.xlsx`. After a curator has reviewed it (the checklist is in the pipeline's README):

```powershell
Move-Item data\DB.xlsx data\DB_before_<YYYY-MM-DD>.xlsx
Copy-Item <path>\DB_reviewed_<date>.xlsx data\DB.xlsx
```

Then continue from step 3 of 6.2. The importer always reads `data/DB.xlsx`; it has no option for another file name.

Afterwards, copy the new `data/DB.xlsx` into the pipeline as its base workbook, so its next run starts from what is live. Do the same after hand corrections (6.2). Otherwise the next pipeline output brings the old values back.

### 6.4 Importer messages

The import runs as one transaction. If anything fails, nothing changes and it prints `Import interrupted -> rolled back. The database is unchanged.` On success it prints `Import committed.` Read the messages in between:

| Message | Meaning | Action |
|---|---|---|
| `[STRUCTURE] N row(s) have no structure and were NOT imported` | Those rows are missing from the site. | Fill column B and re-import. |
| `nameModel 'X' absent de MODEL_DEFS` | Model X was imported without parameter definitions, so no curve can be drawn. | Fix the spelling, or add the model ([8.2](#82-add-a-new-model-type)). |
| `Ligne N: type 'X' unknown (expected OAR or Target)` | Column O has another value. | Write `OAR` or `Target`. |
| `… not found …` / `… → insertion with NULL` | A value could not be linked or parsed and was left empty. | Check that cell in row N. |

`validate_import.py` is read-only. It compares the number of records with the workbook, looks for broken links between tables, and checks each database row against its spreadsheet row. Fix any mismatch before publishing.

---

## 7. Update the glossary

The glossary page (`glossary.php`) reads the `glossary` table. Its source is `data/Glossario_total_bcf.csv`, with exactly four columns:

| Column | Content |
|---|---|
| `Term` | The term (required). Terms starting with a non-Latin symbol, such as Greek letters, get their own section. |
| `Definition` | The text shown. If it is long, end it with `Read More...` and put the rest in `ReadMore`. The page removes the marker and shows a "Read more" button. |
| `ReadMore` | The hidden continuation, or empty. |
| `Visible` | `1` = shown on the site. `0` or empty = kept in the database as a draft, not shown. |

1. Edit the CSV in Excel and save it with **File → Save As → "CSV UTF-8 (Comma delimited)"**. Plain "CSV" corrupts Greek letters and symbols. Keep the four headers unchanged.
2. Import locally:

   ```powershell
   python scripts/import_glossary.py --local
   ```

   It empties and refills only the `glossary` table, prints how many terms are visible and hidden, and regenerates `db/glossary.sql`.
3. Check <http://localhost/4radbl/glossary.php>: the term's letter section, special characters, visibility and "Read more".
4. Publish: with the VPN on, run `python scripts/import_glossary.py --prod` and type `prod` when asked. It replaces every glossary row on the live site.
5. Commit the CSV and `db/glossary.sql`.

`python scripts/import_glossary.py --sql` regenerates `db/glossary.sql` without touching any database.

---

## 8. Change website content or code

Always edit here, check on <http://localhost/4radbl/>, commit, then upload ([9.2](#92-upload-changed-website-files)).

### 8.1 Model explanations, equations and references

Edit `web/includes/model_descriptions.php`. Each model is one entry:

```php
'lkb' => [
    'short' => 'One or two sentences shown in the list of models.',
    'long'  => <<<'HTML'
<p>Full explanation, in HTML.</p>
<div class="formula">\[ t = \frac{D - TD_{50}(V)}{m \cdot TD_{50}(V)} \]</div>
HTML,
    'references' => [
        'Author A, et al. Title. Journal. Year. <a href="https://doi.org/…">doi</a>',
    ],
],
```

- The key is matched to the model name in the database, ignoring case, dashes, underscores and double spaces (`'logit eud'` matches "Logit-EUD"). For other spellings, add a line to `$MODEL_DESCRIPTION_ALIASES` near the end of the file.
- Write LaTeX between `\[ … \]` for a displayed equation, or `\( … \)` inside a sentence. MathJax draws them.
- `$MODEL_DISPLAY_ORDER` lists the models shown first; the rest are alphabetical.
- An entry whose `short` and `long` are both empty counts as "no description yet".
- Keep the `<<<'HTML'` … `HTML,` block intact. A PHP syntax error here breaks every page that lists models, so check the local site after each edit.

### 8.2 Add a new model type

A model type (for example "LKB" or "Seriality") defines which parameters a record has and how its curve is drawn.

1. **Importer:** in `scripts/bddDistance.py`, add the model to `MODEL_DEFS` with its name in lower case and its parameters. Parameter names must be among `D50`, `s`, `g` (γ), `m`, `n`, `k`, the parameter column groups of `DB.xlsx`:

   ```python
   "my model": {"params": [("D50", "Gy"), ("k", "noUnity")], "reference": None},
   ```

2. **Description:** add an entry to `web/includes/model_descriptions.php` ([8.1](#81-model-explanations-equations-and-references)).
3. **Curve:** in `web/assets/js/filter_results.js`, the dose-response formulas are in a `switch` on the model name (around line 1300). Add a `case`. Unknown models fall back to the Poisson curve when they have a γ value, which may be wrong.
4. **Pipeline:** if the 4radiobiology-pipeline project should extract this model, add it there too (see its README).
5. Re-import locally, check the plot and the description page, then publish.

### 8.3 Website files

| File (in `web/`) | What it is |
|---|---|
| `index.php` | Home page. |
| `design3.php` | **Model Comparison**: filters, table and parameter views, dose-response plots, CSV export. |
| `includes/filter.php` | Server side of Model Comparison: receives the filter choices and answers with JSON. |
| `includes/getTreatmentDetails.php` | Data for the detail tabs of a selected record. |
| `assets/js/filter_results.js` | Model Comparison behaviour: filters, tables, plots, curve formulas, CSV export. |
| `more_details.php` | Full detail page of one record (`?id=<idStudiedModel>`). |
| `models_available.php` | "Endpoints Models Description" list. |
| `model_description.php` | One model's page (`?model=<name>`): explanation, equations, references. |
| `includes/model_descriptions.php` | Texts of the model pages ([8.1](#81-model-explanations-equations-and-references)). |
| `glossary.php`, `includes/glossary.php`, `assets/js/glossary.js` | Glossary page. |
| `useful_links.php` | Useful links page. |
| `includes/nav_active.php` | Highlights the current page in the menu. |
| `includes/db.php` | Database connection ([Configuration](#4-configuration-values-you-must-fill-in)). |
| `assets/css/*.css` | Styles: `style.css` (shared), `style_home.css`, `style_design3.css`. |
| `assets/js/site_search.js`, `abbreviations.js`, `scroll_buttons.js`, `index.js` | Site search, abbreviation tooltips, scroll buttons, home page. |
| `assets/images/` | Logos. |
| `google51b92a8bb5732a1d.html` | Google Search Console ownership check. **Do not delete or rename it.** |

After a change, test the whole user journey it touches:

- filter combinations offer only values that have records
- the table/parameter view choice persists
- plots use the selected record's parameters
- "More Details" shows the right study
- the CSV export matches the selection

Check a phone-sized window as well as desktop, and the browser console (F12) for JavaScript errors.

### 8.4 Search engines

When you add, remove or rename a public page, update `web/sitemap.xml` (one `<url>` per page, with `<lastmod>`). `web/robots.txt` allows everything and points to the sitemap; avoid blocking public pages by mistake.

---

## 9. Publish to the live site

Only after the change has been tested locally and the site owner has approved the release. You need the access listed in [section 3](#access-to-ask-the-site-owner-for) and the production values filled in ([section 4](#4-configuration-values-you-must-fill-in)).

### 9.1 Publish data (records or glossary)

1. Connect to the **FCUL VPN**.
2. **Back up the production database** to a folder outside the repository. You are asked for the password:

   ```powershell
   C:\xampp\mysql\bin\mysqldump.exe -h <prod-host> -u <prod-user> -p --single-transaction --default-character-set=utf8mb4 db_4radbl --result-file=<backup-folder>\db_4radbl_prod_<YYYY-MM-DD>.sql
   ```

   Check that the file is not empty. Use `--result-file` rather than `>`: in Windows PowerShell, `>` can write the file in an encoding MySQL cannot read back.
3. **Import.** It asks you to type `prod` before it changes anything:

   ```powershell
   python scripts/bddDistance.py --prod
   ```

   For the glossary, run `python scripts/import_glossary.py --prod` instead.
4. **Validate** (read-only, no confirmation): `python scripts/validate_import.py --prod`
5. **Check the live site** with the checklist in 9.3. Data changes are visible immediately.

If the production import fails with `1366 Incorrect string value` or `1267 Illegal mix of collations`, the production tables are still `latin1`. Nothing was changed, because the import rolls back. With the owner's approval and a fresh backup, run `db/to_utf8mb4.sql` on production once (instructions at the top of that file), then import again.

### 9.2 Upload changed website files

The live site is the contents of `web/`, copied to the server by SFTP/FTP. `web/index.php` is served as `https://4radiobiology.rd.ciencias.ulisboa.pt/index.php`.

1. Connect with your SFTP client, using the account and site folder from the site owner.
2. **Download a copy of every file you are about to replace** into a dated folder. That copy is your rollback.
3. Upload only the files you changed, to the same relative path.
4. **Do not upload `includes/db.php`.** The copy on the server holds the working production values; the one in this repository is blank. If the connection code itself must change, fill in the production values for that one upload, then blank them again before committing.
5. Never upload `scripts/`, `data/`, `db/` or `README.md`. They are not part of the website.
6. Reload the changed pages with Ctrl+F5, to bypass the browser cache.

### 9.3 Release checklist

Before:

- [ ] Change tested on the local site against an up-to-date local database.
- [ ] For data: every new or changed row checked; `validate_import.py --local` clean.
- [ ] Site owner approved the release.
- [ ] Production database backed up (9.1 step 2). For file changes, the server's current files downloaded (9.2 step 2).

After, on the live site:

- [ ] Home page loads, without a database error.
- [ ] Model Comparison: filters work, a table appears, one plot draws, "More Details" opens the right study, CSV export downloads.
- [ ] Endpoints/Models page and one model page (equations rendered).
- [ ] Glossary: search and "Read more".
- [ ] For a data import: `validate_import.py --prod` clean.

Then commit, with a message that says what was released, for example "Add 42 records from pipeline run 20270115_101500; reviewed by <name>".

### 9.4 Rollback

- **Data:** restore the backup (VPN on; you are asked for the password):

  ```powershell
  C:\xampp\mysql\bin\mysql.exe -h <prod-host> -u <prod-user> -p db_4radbl -e "source <backup-folder>/db_4radbl_prod_<YYYY-MM-DD>.sql"
  ```

  Or re-import the previous workbook: copy `data/DB_before_<date>.xlsx` back to `data/DB.xlsx` and run `python scripts/bddDistance.py --prod`.
- **Files:** upload the copies you downloaded before the release.

---

## 10. Command reference

Run from the `4radiobiology-platform` folder:

```powershell
python scripts/test_transforms.py            # unit tests, no database needed
python scripts/bddDistance.py --local        # import DB.xlsx into the local database
python scripts/validate_import.py --local    # check the local import (read-only)
python scripts/import_glossary.py --local    # import the glossary locally
python scripts/import_glossary.py --sql      # only regenerate db/glossary.sql

python scripts/bddDistance.py --prod         # import to PRODUCTION (VPN, asks you to type 'prod')
python scripts/validate_import.py --prod     # check production (read-only)
python scripts/import_glossary.py --prod     # glossary to PRODUCTION (VPN, asks you to type 'prod')
python scripts/dump_schema.py                # refresh db/schema.sql from production (VPN, read-only; rarely needed)
```

Without `--local` or `--prod`, the scripts use the local database.

After `dump_schema.py`, reload `db/schema.sql` and `db/to_utf8mb4.sql` locally ([5.2](#52-create-the-local-database) step 4).

---

## 11. Troubleshooting

### Database and import

| Symptom | Cause and fix |
|---|---|
| `Production connection not configured` | The `PROD` values in `scripts/db_config.py` are empty ([section 4](#4-configuration-values-you-must-fill-in)). |
| `Can't connect to MySQL server on '127.0.0.1'` | MySQL is not started in XAMPP. |
| `Access denied for user 'root'` | Local password is not `root`. Repeat step 2 of [5.2](#52-create-the-local-database). |
| `Unknown database 'db_4radbl'` | Step 3 of 5.2 was skipped. |
| Production connection times out | VPN not connected. |
| `ERROR 1366 Incorrect string value` or `1267 Illegal mix of collations` | Tables are still `latin1`. Run `db/to_utf8mb4.sql` (5.2 step 4; for production see 9.1). |
| `Unknown collation: 'utf8mb4_uca1400_ai_ci'` when loading `schema.sql` | The schema came from a newer server. Replace every `utf8mb4_uca1400_ai_ci` with `utf8mb4_general_ci` in `db/schema.sql` and load it again. |
| `AttributeError: 'DataFrame' object has no attribute 'applymap'` | pandas 3 is installed. Run `python -m pip install -r requirements.txt`, which brings pandas back below 3. |
| `ModuleNotFoundError: No module named …` | Install the packages in [5.1](#51-get-the-code-and-the-python-packages). |
| Values land in the wrong fields on the site | A column was inserted, deleted or moved in `DB.xlsx`, or `DataToBeImported` is not the first sheet. Compare the header row with `DB_before_<date>.xlsx`. |
| The same option appears twice in a filter | Two spellings of one value in `DB.xlsx`. Make them identical and re-import. |
| A record has no curve | Its model is not in `MODEL_DEFS`, it has no parameter values, or the model has no formula in `filter_results.js` ([8.2](#82-add-a-new-model-type)). |
| `validate_import.py` reports fewer records than rows | Rows were dropped, usually for a missing structure. Read the importer's messages. |
| Port 3306 already in use | Another MySQL is running. Stop it, or change the port in `scripts/db_config.py` and `web/includes/db.php`. |

### Website

| Symptom | Cause and fix |
|---|---|
| Blank page or "Error connecting to database" | Local: MySQL not started. Live: the server's `db.php` values or the database server; tell the site owner. |
| `Not Found` at `http://localhost/4radbl/` | The symbolic link in [5.4](#54-serve-the-website-locally) is missing or points to the wrong folder. |
| Equations show as raw LaTeX | MathJax did not load (no internet), or a `\[` / `\]` is unbalanced in the description. |
| Change not visible on the live site | Browser cache (Ctrl+F5), or the file went to the wrong server folder. |

---

## 12. Security

- **Never commit credentials.** Production values go only in your local `scripts/db_config.py` (with `skip-worktree`, [section 4](#4-configuration-values-you-must-fill-in)) and in the server's `web/includes/db.php`.
- **If a credential leaks** into a commit, an issue or a message, ask the site owner to change it at once. Removing it later does not remove it from git history.
- **Backups** of production go outside the repository (`db_4radbl_*.sql` is ignored by git as a safety net). Keep them at least until the next successful release.
- **Do not commit** `__pycache__/`, database dumps, `.env` files or Word exports (`*.docx`); `.gitignore` covers them.
- **Git remotes must not contain tokens.** Check with `git remote -v`; a URL like `https://<user>:<token>@github.com/…` exposes the token. Use Git Credential Manager or SSH keys.
