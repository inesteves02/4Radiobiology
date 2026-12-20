"""
Import data/Glossario_total_bcf.csv into the `glossary` table.

The CSV is the source of truth for the glossary shown on web/glossary.php:
one line per term, with the same four columns as the table
(Term, Definition, ReadMore, Visible).

Usage:
    python scripts/import_glossary.py            # local (XAMPP), default
    python scripts/import_glossary.py --local    # local, explicit
    python scripts/import_glossary.py --prod     # PRODUCTION (FCUL VPN required)
    python scripts/import_glossary.py --sql      # no DB: just rewrite db/glossary.sql

Destructive on the `glossary` table only: it TRUNCATEs it and re-inserts every
CSV line, so re-running after editing the CSV always leaves the table in sync.
"""
import csv
import io
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(BASE_DIR, "data", "Glossario_total_bcf.csv")
SQL_PATH = os.path.join(BASE_DIR, "db", "glossary.sql")

# kept identical in db/schema.sql, so a fresh local database already has the table
CREATE_TABLE = """CREATE TABLE IF NOT EXISTS `glossary` (
  `idGlossary` int(11) NOT NULL AUTO_INCREMENT,
  `term` varchar(250) NOT NULL,
  `definition` text DEFAULT NULL,
  `readMore` text DEFAULT NULL,
  `visible` tinyint(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (`idGlossary`),
  KEY `term` (`term`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci"""


def parse_visible(raw):
    """The Visible column is the 1/0 curation flag of the glossary page.

    Every CSV line is imported, but only the ones explicitly marked 1 are shown
    on web/glossary.php: an empty cell means the term has not been approved for
    the page yet, so it is stored hidden.
    """
    value = (raw or "").strip().lower()
    return 1 if value in ("1", "yes", "true", "y") else 0


def read_text():
    """Read the CSV, insisting on UTF-8.

    Excel on macOS exports Mac Roman instead: en dashes come out as 0xD0 and the
    characters it cannot hold are replaced by a literal "?" (the alpha/beta ratio
    was exported as "?/? ratio"). Decoding that as anything else would push
    mojibake into the table, so stop and say what to do about it.
    """
    raw = open(CSV_PATH, "rb").read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise SystemExit(
            f"{CSV_PATH} is not UTF-8 "
            f"(byte 0x{raw[exc.start]:02x} at offset {exc.start}).\n"
            "Re-save it from Excel as 'CSV UTF-8', then check the Greek letters "
            "survived the export - they are the first thing Mac Roman drops."
        )


def read_rows():
    """Return the CSV lines as (term, definition, readMore, visible) tuples."""
    rows = []
    with io.StringIO(read_text()) as f:
        for lineno, row in enumerate(csv.DictReader(f), start=2):
            term = (row.get("Term") or "").strip()
            if not term:
                print(f"  line {lineno}: no term, skipped")
                continue
            definition = (row.get("Definition") or "").strip()
            read_more = (row.get("ReadMore") or "").strip()
            rows.append((term, definition, read_more, parse_visible(row.get("Visible"))))
    return rows


def write_sql(rows):
    """Rewrite db/glossary.sql (structure + data) from the CSV."""
    def quote(value):
        if value == "":
            return "NULL"
        return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"

    lines = [
        "-- Glossary table of db_4radbl (structure + data).",
        "-- Generated from data/Glossario_total_bcf.csv by scripts/import_glossary.py --sql.",
        "-- Do not edit by hand: edit the CSV and re-run the script.",
        "",
        "DROP TABLE IF EXISTS `glossary`;",
        CREATE_TABLE.replace("CREATE TABLE IF NOT EXISTS", "CREATE TABLE") + ";",
        "",
        "INSERT INTO `glossary` (`term`, `definition`, `readMore`, `visible`) VALUES",
    ]
    values = [
        f"({quote(term)}, {quote(definition)}, {quote(read_more)}, {visible})"
        for term, definition, read_more, visible in rows
    ]
    lines.append(",\n".join(values) + ";")
    lines.append("")

    with open(SQL_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    print(f"Wrote {len(rows)} rows to {SQL_PATH}")


def import_to_db(rows):
    from sqlalchemy import text
    from db_config import get_engine

    engine = get_engine(destructive=True)
    with engine.begin() as conn:
        conn.execute(text(CREATE_TABLE))
        conn.execute(text("TRUNCATE TABLE `glossary`"))
        conn.execute(
            text(
                "INSERT INTO `glossary` (`term`, `definition`, `readMore`, `visible`) "
                "VALUES (:term, :definition, :readMore, :visible)"
            ),
            [
                {
                    "term": term,
                    "definition": definition or None,
                    "readMore": read_more or None,
                    "visible": visible,
                }
                for term, definition, read_more, visible in rows
            ],
        )
    hidden = sum(1 for r in rows if r[3] == 0)
    print(f"Imported {len(rows)} terms ({len(rows) - hidden} visible, {hidden} hidden).")


def main():
    rows = read_rows()
    print(f"Read {len(rows)} terms from {CSV_PATH}")

    write_sql(rows)  # the .sql seed always mirrors the CSV

    if "--sql" in sys.argv:
        print("--sql: database untouched.")
        return
    import_to_db(rows)


if __name__ == "__main__":
    main()
