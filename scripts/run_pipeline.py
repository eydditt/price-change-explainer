"""Build the deterministic comparison and data-quality reports in one command."""
from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.comparison_report import main as comparison_main
from scripts.data_quality_report import main as quality_main


def main() -> int:
    if not os.environ.get("CAPSTONE1_DATA_ROOT"):
        print("Set CAPSTONE1_DATA_ROOT to Capstone1_student or sample_data first.")
        return 2
    report_dir = Path(os.environ.get("PCE_REPORT_DIR", ".data")).expanduser().resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    os.environ["PCE_REPORT_DIR"] = str(report_dir)
    if comparison_main() != 0:
        return 2
    if quality_main() != 0:
        return 2
    print(f"\nAll reports are ready in: {report_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
