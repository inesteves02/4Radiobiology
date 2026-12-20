"""
Tests for the PURE data-transformation helpers in bddDistance.py.

bddDistance.py runs destructive DB code (DELETE FROM ...) at import time and has
no `if __name__ == "__main__"` guard, so we cannot import it directly. Instead we
parse its source and load ONLY the function definitions (no top-level code, no DB
connection, no Excel read). That lets us test the real functions in isolation.

Run:  python local_dev/test_transforms.py
   or: pytest test_transforms.py
"""
import ast
import math
import os
import re

import pandas as pd

SRC = os.path.join(os.path.dirname(__file__), "bddDistance.py")


def load_pure_functions():
    """Return a namespace containing only the function defs from bddDistance.py."""
    with open(SRC, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    # Keep only top-level function definitions, and only undecorated ones. The
    # pure helpers carry no decorator; the transaction plumbing does
    # (@contextmanager, @atexit.register) and its decorators reference imports
    # this namespace deliberately does not provide.
    tree.body = [n for n in tree.body
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and not n.decorator_list]
    ns = {"pd": pd, "math": math, "re": re}
    exec(compile(tree, SRC, "exec"), ns)  # noqa: S102 - loading our own source
    return ns


fns = load_pure_functions()


def check(name, got, expected):
    status = "PASS" if got == expected else "FAIL"
    print(f"  [{status}] {name}: got {got!r}, expected {expected!r}")
    return status == "PASS"


def run():
    ok = True

    split_range = fns["split_range"]
    ok &= check("split_range('10-20')", split_range("10-20", float("nan")), (10.0, 20.0))
    ok &= check("split_range('30–40' en-dash)", split_range("30–40", float("nan")), (30.0, 40.0))
    ok &= check("split_range(5, 9)", split_range(5, 9), (5.0, 9.0))
    # KNOWN QUIRK: a single value with an empty (NaN) 2nd column leaks NaN through
    # instead of returning None, because isinstance(NaN, float) is True.
    v1, v2 = split_range("45,5", float("nan"))
    ok &= check("split_range('45,5') first value", v1, 45.5)
    print(f"  [NOTE] split_range('45,5') second value = {v2!r} "
          f"(NaN leaks through; likely should be None)")

    safe_float = fns["safe_float"]
    ok &= check("safe_float('3,14')", safe_float("3,14"), 3.14)
    ok &= check("safe_float('inf')", safe_float("inf"), 9999)
    ok &= check("safe_float('abc')", safe_float("abc"), None)
    ok &= check("safe_float(nan)", safe_float(float("nan")), None)

    safe_int = fns["safe_int"]
    ok &= check("safe_int('42')", safe_int("42"), 42)
    ok &= check("safe_int('x')", safe_int("x"), None)

    safe_boolean = fns["safe_boolean"]
    ok &= check("safe_boolean('Yes')", safe_boolean("Yes"), True)
    ok &= check("safe_boolean('non')", safe_boolean("non"), False)
    ok &= check("safe_boolean('maybe')", safe_boolean("maybe"), None)

    extract_country = fns["extract_country"]
    ok &= check("extract_country('Karolinska Inst.')", extract_country("Karolinska Inst."), "Sweden")
    ok &= check("extract_country('MD Anderson')", extract_country("MD Anderson"), "USA")
    ok &= check("extract_country('unknown place')", extract_country("unknown place"), None)

    map_algorithm = fns["map_algorithm"]
    ok &= check("map_algorithm('Pencil Beam')", map_algorithm("Pencil Beam"), "pencilBeams")
    ok &= check("map_algorithm('AAA')", map_algorithm("AAA"), "AAA")
    ok &= check("map_algorithm('NR')", map_algorithm("NR"), None)

    parse_age_range = fns["parse_age_range"]
    ok &= check("parse_age_range('45-60')", parse_age_range("45-60"), (45, 60))
    ok &= check("parse_age_range('NR')", parse_age_range("NR"), (None, None))

    # Institution accrual period (Excel column BQ): free text, a dozen shapes.
    # A start is the first day of its year/month, an end the last one.
    period = fns["parse_institution_period"]
    ok &= check("period('2021')", period("2021"), ("2021-01-01", "2021-12-31", None))
    ok &= check("period('1964-2000')", period("1964-2000"), ("1964-01-01", "2000-12-31", None))
    ok &= check("period('2018–2020' en-dash)", period("2018–2020"),
                ("2018-01-01", "2020-12-31", None))
    ok &= check("period('April 2006 to February 2012')", period("April 2006 to February 2012"),
                ("2006-04-01", "2012-02-29", None))   # 2012 is a leap year
    ok &= check("period('December 2020 – May 2022')", period("December 2020 – May 2022"),
                ("2020-12-01", "2022-05-31", None))
    ok &= check("period('2021-05-01 to 2024-01-01')", period("2021-05-01 to 2024-01-01"),
                ("2021-05-01", "2024-01-01", None))
    ok &= check("period('2023-08-23')", period("2023-08-23"),
                ("2023-08-23", "2023-08-23", None))   # was 2023-01-01..1900-01-08
    ok &= check("period('2006-06–2025-03')", period("2006-06–2025-03"),
                ("2006-06-01", "2025-03-31", None))
    ok &= check("period('2007–2021 (UMCG), 2015–2021 (MDACC)')",
                period("2007–2021 (UMCG), 2015–2021 (MDACC)"),
                ("2007-01-01", "2021-12-31", None))
    ok &= check("period('1990s')", period("1990s"), ("1990-01-01", "1999-12-31", None))
    ok &= check("period(2008) int cell", period(2008), ("2008-01-01", "2008-12-31", None))
    ok &= check("period(NaN)", period(float("nan")), (None, None, None))
    ok &= check("period('NR')", period("NR"), (None, None, "no date found"))

    days_in_month = fns["days_in_month"]
    ok &= check("days_in_month(2012, 2)", days_in_month(2012, 2), 29)
    ok &= check("days_in_month(1900, 2)", days_in_month(1900, 2), 28)

    excel_col_to_index = fns["excel_col_to_index"]
    ok &= check("excel_col_to_index('A')", excel_col_to_index("A"), 0)
    ok &= check("excel_col_to_index('AA')", excel_col_to_index("AA"), 26)

    print()
    print("ALL PASSED" if ok else "SOME TESTS FAILED")
    return ok


# pytest entry point
def test_pure_functions():
    assert run()


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
