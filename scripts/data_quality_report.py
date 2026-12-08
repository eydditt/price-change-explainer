r"""Run deterministic data-quality checks against the lecturer's read-only exports.

Usage from CMD:
    set CAPSTONE1_DATA_ROOT=..\Capstone1_student
    uv run python scripts\data_quality_report.py

The script reads the original exports and workbooks only. It writes reports under
.data/, which is excluded from version control.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path

from price_change_explainer.data_quality import run_data_quality_checks
from price_change_explainer.excel_parsers import parse_price_list_folder
from price_change_explainer.sap_parsers import (
    parse_bom_csv,
    parse_lfa1,
    parse_mara,
    parse_price_conditions_csv,
    parse_tcurr,
)
from price_change_explainer.vendor_matching import (
    VendorMatcher,
    load_aliases,
    match_price_records,
    resolve_alias_file,
)


def _relative_source_ref(ref, data_root: Path) -> dict[str, object]:
    path = Path(ref.file_path)
    try:
        display_path = path.relative_to(data_root).as_posix()
    except ValueError:
        display_path = path.as_posix()
    return {
        "file": display_path,
        "sheet": ref.sheet or "",
        "row": ref.row,
        "field": ref.field or "",
        "original_value": ref.original_value or "",
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    root_value = os.environ.get("CAPSTONE1_DATA_ROOT")
    if not root_value:
        print("ERROR: Set CAPSTONE1_DATA_ROOT to the lecturer data folder first.")
        print(r"Example: set CAPSTONE1_DATA_ROOT=..\Capstone1_student")
        return 2

    data_root = Path(root_value).expanduser().resolve()
    exports = data_root / "exports"
    price_lists = data_root / "company_files" / "price_lists"
    required = [
        exports / "SE16_MARA.txt",
        exports / "SE16_LFA1.txt",
        exports / "SE16_TCURR.txt",
        exports / "SAP_EXPORT_PRICE_CONDITIONS.csv",
        exports / "SAP_EXPORT_BOM.csv",
    ]
    missing = [path for path in required if not path.is_file()]
    if missing:
        print("ERROR: Required source files are missing:")
        for path in missing:
            print(f"  {path}")
        return 2
    if not price_lists.is_dir():
        print(f"ERROR: Price-list folder not found: {price_lists}")
        return 2

    project_root = Path(__file__).resolve().parents[1]
    alias_path = resolve_alias_file(data_root, project_root / "config" / "vendor_aliases.csv")
    if not alias_path.is_file():
        print(f"ERROR: Reviewed vendor alias file not found: {alias_path}")
        return 2

    print(f"Reading source data from: {data_root}")
    materials = parse_mara(exports / "SE16_MARA.txt")
    vendors = parse_lfa1(exports / "SE16_LFA1.txt")
    rates = parse_tcurr(exports / "SE16_TCURR.txt")
    conditions = parse_price_conditions_csv(
        exports / "SAP_EXPORT_PRICE_CONDITIONS.csv"
    )
    current_bom = parse_bom_csv(exports / "SAP_EXPORT_BOM.csv")
    records = parse_price_list_folder(price_lists)

    matcher = VendorMatcher(vendors, load_aliases(alias_path))
    matches = match_price_records(matcher, records)
    issues = run_data_quality_checks(
        records,
        matcher=matcher,
        materials=materials,
        exchange_rates=rates,
        sap_conditions=conditions,
        current_bom_lines=current_bom,
        vendor_matches=matches,
    )

    out_dir = Path(os.environ.get("PCE_REPORT_DIR", project_root / ".data")).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "data_quality_issues.csv"
    json_path = out_dir / "data_quality_summary.json"

    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "code", "severity", "message", "related_record_ids",
                "source_refs",
            ],
        )
        writer.writeheader()
        for issue in issues:
            refs = [
                _relative_source_ref(ref, data_root)
                for ref in issue.source_refs
            ]
            writer.writerow({
                "code": issue.code,
                "severity": issue.severity,
                "message": issue.message,
                "related_record_ids": json.dumps(issue.related_record_ids),
                "source_refs": json.dumps(refs, ensure_ascii=False),
            })

    code_counts = Counter(issue.code for issue in issues)
    severity_counts = Counter(issue.severity for issue in issues)
    supplier_status_counts = Counter(result.status.value for _, result in matches)
    summary = {
        "source_inventory": {
            "materials": len(materials),
            "vendors": len(vendors),
            "exchange_rates": len(rates),
            "sap_price_conditions": len(conditions),
            "current_bom_lines": len(current_bom),
            "excel_price_records": len(records),
        },
        "supplier_match_status": dict(sorted(supplier_status_counts.items())),
        "issue_counts": dict(sorted(code_counts.items())),
        "severity_counts": dict(sorted(severity_counts.items())),
        "total_issues": len(issues),
        "reports": {
            "csv": csv_path.name,
            "json": json_path.name,
        },
        "limitations": [
            "An issue count is a count of findings, not necessarily a count of unique products.",
            "A fuzzy or ambiguous supplier match is never auto-confirmed.",
            "SAP/Excel price comparison is performed only when supplier identity and FX are confirmed.",
            "The SAP export remains authoritative; a conflict is reported, not silently resolved.",
            "If an Excel layout omits price-per, comparison uses the active SAP condition's price-per and labels that assumption in the finding.",
            "The conflict tolerance is scaled by the SAP pricing quantity before comparing normalized unit prices.",
        ],
    }
    json_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print("\nSOURCE INVENTORY")
    for name, count in summary["source_inventory"].items():
        print(f"  {name}: {count}")
    print("\nSUPPLIER MATCH STATUS")
    for name, count in summary["supplier_match_status"].items():
        print(f"  {name}: {count}")
    print("\nDATA-QUALITY FINDINGS")
    for code, count in summary["issue_counts"].items():
        print(f"  {code}: {count}")
    print(f"\nTotal findings: {len(issues)}")
    print(f"CSV report: {csv_path}")
    print(f"JSON summary: {json_path}")
    print("\nReview high-severity findings and sample source references before treating")
    print("the report as validated. No source workbook or SAP export was modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
