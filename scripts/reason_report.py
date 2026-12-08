"""Read-only report: every distinct supplier reason in the Excel price lists.

Usage (cmd):
    set CAPSTONE1_DATA_ROOT=..\\Capstone1_student
    uv run python scripts\\reason_report.py
Writes .data\\reason_report.csv (ignored by git). Nothing is modified.
"""

import csv
import os
import sys
from collections import Counter
from pathlib import Path

from price_change_explainer.excel_parsers import parse_price_list_folder


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    root_value = os.environ.get("CAPSTONE1_DATA_ROOT")
    if not root_value:
        print("Set CAPSTONE1_DATA_ROOT first.")
        return 1
    records = parse_price_list_folder(
        Path(root_value) / "company_files" / "price_lists"
    )

    print(f"Records: {len(records)}")
    flag_counts = Counter(flag for r in records for flag in r.quality_flags)
    print("Quality flags from the parser:")
    for flag, count in sorted(flag_counts.items()):
        print(f"  {flag}: {count}")

    rows = []
    for year in (2026, 2027):
        reasons = Counter(
            r.reason_raw for r in records if r.effective_date.year == year
        )
        print(f"\nYEAR {year}: {sum(reasons.values())} records, "
              f"{len(reasons)} distinct reasons")
        for reason, count in sorted(
            reasons.items(), key=lambda item: (-item[1], str(item[0]))
        ):
            print(f"  {count:3d} | {reason!r}")
            rows.append([year, count, reason if reason is not None else ""])

    out_dir = Path(".data")
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / "reason_report.csv"
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["year", "count", "reason"])
        writer.writerows(rows)
    print(f"\nFull report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
