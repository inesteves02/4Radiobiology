"""
Dump the PRODUCTION database *structure* (no data) to db/schema.sql.

Read-only: issues only SHOW TABLES / SHOW CREATE TABLE. It never writes to prod.
Run once to bootstrap the local mock database.

The production connection is read from PROD in db_config.py: fill it in there.
"""
import os

import pymysql

from db_config import PROD as _PROD_CONFIG

# --- production (source) connection - READ ONLY ---
PROD = dict(_PROD_CONFIG, charset="utf8mb4")
if not (PROD["host"] and PROD["user"] and PROD["password"]):
    raise SystemExit(
        "Production connection not configured: fill in host, user and "
        "password in PROD in scripts/db_config.py (see README -> Configuration)."
    )

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE_DIR, "db", "schema.sql")


def main():
    conn = pymysql.connect(**PROD)
    print(f"Connected to {PROD['host']}/{PROD['database']}")
    with conn.cursor() as cur:
        cur.execute("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'")
        tables = [row[0] for row in cur.fetchall()]
        views_cur = conn.cursor()
        views_cur.execute("SHOW FULL TABLES WHERE Table_type = 'VIEW'")
        views = [row[0] for row in views_cur.fetchall()]

        lines = [
            "-- Schema dump of db_4radbl (structure only, no data)",
            "SET FOREIGN_KEY_CHECKS=0;",
            "",
        ]
        for t in tables:
            cur.execute(f"SHOW CREATE TABLE `{t}`")
            ddl = cur.fetchone()[1]
            lines.append(f"DROP TABLE IF EXISTS `{t}`;")
            lines.append(ddl + ";")
            lines.append("")
            print(f"  table  {t}")

        for v in views:
            cur.execute(f"SHOW CREATE VIEW `{v}`")
            ddl = cur.fetchone()[1]
            lines.append(f"DROP VIEW IF EXISTS `{v}`;")
            lines.append(ddl + ";")
            lines.append("")
            print(f"  view   {v}")

        lines.append("SET FOREIGN_KEY_CHECKS=1;")

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    conn.close()
    print(f"\nWrote {len(tables)} tables + {len(views)} views to {OUT}")


if __name__ == "__main__":
    main()
