r"""Generate deterministic FY2025/FY2026 product comparison reports.

CMD:
    set CAPSTONE1_DATA_ROOT=..\Capstone1_student
    uv run python scripts\comparison_report.py
"""
from __future__ import annotations

import csv
import json
import os
import sys
from dataclasses import asdict, is_dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from price_change_explainer.comparison_engine import compare_all_products
from price_change_explainer.excel_parsers import (
    parse_old_bom_folder,
    parse_price_list_folder,
)
from price_change_explainer.sap_parsers import (
    parse_costed_bom_csv,
    parse_lfa1,
)
from price_change_explainer.vendor_matching import (
    VendorMatcher,
    load_aliases,
    resolve_alias_file,
)


def _json_value(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, tuple):
        return list(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _relative_ref(ref):
    return {
        "file": ref.file_path,
        "sheet": ref.sheet,
        "row": ref.row,
        "field": ref.field,
        "original_value": ref.original_value,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    root_value = os.environ.get("CAPSTONE1_DATA_ROOT")
    if not root_value:
        print("ERROR: Set CAPSTONE1_DATA_ROOT to the lecturer data folder.")
        print(r"Example: set CAPSTONE1_DATA_ROOT=..\Capstone1_student")
        return 2

    data_root = Path(root_value).expanduser().resolve()
    exports = data_root / "exports"
    company = data_root / "company_files"
    required = [
        exports / "SAP_EXPORT_COSTED_BOM.csv",
        exports / "SE16_LFA1.txt",
        company / "Old Product Bom",
        company / "price_lists",
    ]
    missing = [path for path in required if not path.exists()]
    if missing:
        print("ERROR: Required source paths are missing:")
        for path in missing:
            print(f"  {path}")
        return 2

    project_root = Path(__file__).resolve().parents[1]
    old_costings = parse_old_bom_folder(company / "Old Product Bom")
    current_lines = parse_costed_bom_csv(
        exports / "SAP_EXPORT_COSTED_BOM.csv"
    )
    records = parse_price_list_folder(company / "price_lists")
    vendors = parse_lfa1(exports / "SE16_LFA1.txt")
    alias_path = resolve_alias_file(data_root, project_root / "config" / "vendor_aliases.csv")
    matcher = VendorMatcher(vendors, load_aliases(alias_path))
    comparisons = compare_all_products(
        old_costings,
        current_lines,
        supplier_price_records=records,
        vendor_matcher=matcher,
        remark_year=2026,
    )

    out_dir = Path(os.environ.get("PCE_REPORT_DIR", project_root / ".data")).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "product_comparisons.json"
    csv_path = out_dir / "product_comparison_components.csv"

    payload = []
    for result in comparisons:
        product = asdict(result)
        payload.append(product)
    json_path.write_text(
        json.dumps(payload, default=_json_value, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        fields = [
            "product_id", "product_description", "component_id",
            "component_description", "movement", "old_extended_cost_myr",
            "current_extended_cost_myr", "delta_myr", "contribution_percent",
            "old_source_file", "old_source_sheet", "old_source_row",
            "current_source_file", "current_source_row", "supplier_remarks",
            "warnings",
        ]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for product in comparisons:
            for component in product.components:
                old_ref = component.old_source_ref
                current_ref = component.current_source_ref
                remarks = [
                    {
                        "supplier": remark.supplier_name,
                        "vendor_id": remark.vendor_id,
                        "match_status": remark.match_status,
                        "effective_date": remark.effective_date.isoformat(),
                        "currency": remark.currency,
                        "price": str(remark.price) if remark.price is not None else None,
                        "price_per": str(remark.price_per) if remark.price_per is not None else None,
                        "original_reason": remark.original_reason,
                        "reason_status": remark.reason_status,
                        "reason_display": remark.reason_display,
                        "theme": remark.reason_theme,
                        "source": _relative_ref(remark.source_ref),
                    }
                    for remark in component.supplier_remarks
                ]
                writer.writerow({
                    "product_id": product.product_id,
                    "product_description": product.product_description,
                    "component_id": component.component_id,
                    "component_description": component.component_description,
                    "movement": component.movement,
                    "old_extended_cost_myr": str(component.old_extended_cost_myr),
                    "current_extended_cost_myr": str(component.current_extended_cost_myr),
                    "delta_myr": str(component.delta_myr),
                    "contribution_percent": (
                        str(component.contribution_percent)
                        if component.contribution_percent is not None else ""
                    ),
                    "old_source_file": old_ref.file_path if old_ref else "",
                    "old_source_sheet": old_ref.sheet if old_ref else "",
                    "old_source_row": old_ref.row if old_ref else "",
                    "current_source_file": current_ref.file_path if current_ref else "",
                    "current_source_row": current_ref.row if current_ref else "",
                    "supplier_remarks": json.dumps(remarks, ensure_ascii=False),
                    "warnings": ";".join(component.warnings),
                })

    print(f"Products compared: {len(comparisons)}")
    for result in comparisons:
        print(
            f"{result.product_id} | {result.product_description} | "
            f"FY2025 MYR {result.old_material_cost_myr} | "
            f"FY2026 MYR {result.current_material_cost_myr} | "
            f"change MYR {result.delta_myr} | "
            f"{len(result.changed_components)} changed components"
        )
    print(f"\nJSON report: {json_path}")
    print(f"Component CSV: {csv_path}")
    print("Source exports and workbooks were read only.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
