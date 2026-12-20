"""Callable entry point for the reference-based evaluation.

`evaluate_pipeline.py` is a straight-line script: it loads the data, compares it
and writes the report at module level, so importing it would run the whole
evaluation as a side effect of the import. main_pipeline.py needs a function it
can call at a chosen moment, on paths it chooses, so the script is invoked here
as a subprocess. That also hands every run a clean interpreter, which matters
because the script keeps all of its state in module globals.

Mirrors run_reference_free_evaluation's signature (final_eval.py) so the two
evaluations are called the same way.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "evaluate_pipeline.py"


def run_pipeline_evaluation(manual_xlsx: Path | str,
                            pipeline_csv: Path | str,
                            output_xlsx: Path | str) -> Path:
    """Score `pipeline_csv` against the manual reference DB, writing `output_xlsx`.

    Raises RuntimeError if the evaluation script fails, so the caller reports it
    instead of leaving a missing report unexplained.
    """
    cmd = [
        sys.executable, str(SCRIPT), str(pipeline_csv),
        "--manual-db", str(manual_xlsx),
        "--out", str(output_xlsx),
    ]
    if subprocess.run(cmd).returncode != 0:
        raise RuntimeError(f"{SCRIPT.name} failed — see its output above")
    return Path(output_xlsx)
