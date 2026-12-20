"""
Backfill the Grade/Endpoint split into an already-produced results CSV.

The extractor now splits "Grade >= 2 xerostomia" into Endpoint "Xerostomia" +
Grade ">=2" (see data_extraction.fix_grade_endpoint), but CSVs written before
that still carry the grade inside the endpoint name. This applies the same
rules to an existing file so an old run does not have to be repeated.

    python -m article_data_processing.fix_grade_column results/results_XXXX.csv
    python -m article_data_processing.fix_grade_column results/results_XXXX.csv --dry-run
"""
import argparse
import csv
import io
import os
import shutil
import sys

from article_data_processing.data_extraction.data_extraction import fix_grade_endpoint


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv_path")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the changes without writing the file")
    args = ap.parse_args()

    with io.open(args.csv_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        rows   = list(reader)

    if "Endpoint" not in fields or "Grade" not in fields:
        print("No Endpoint/Grade columns in this CSV", file=sys.stderr)
        return 1

    changed = 0
    for r in rows:
        before = (r.get("Endpoint", ""), r.get("Grade", ""))
        fix_grade_endpoint(r)
        after = (r.get("Endpoint", ""), r.get("Grade", ""))
        if after != before:
            changed += 1
            print(f"  {before[0]!r} [{before[1]}]  ->  {after[0]!r} [{after[1]}]")

    print(f"\n{changed}/{len(rows)} row(s) updated")
    if args.dry_run or not changed:
        return 0

    backup = args.csv_path + ".bak"
    if not os.path.exists(backup):
        shutil.copy2(args.csv_path, backup)
        print(f"Backup written to {backup}")

    with io.open(args.csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Rewrote {args.csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
