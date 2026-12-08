"""Read-only report: match every Excel supplier name against SAP LFA1 vendors.

Usage (cmd):
    set CAPSTONE1_DATA_ROOT=..\\Capstone1_student
    uv run python scripts\\vendor_report.py
Writes .data\\vendor_report.csv (ignored by git). Nothing is modified.
"""

import csv
import os
import sys
from collections import defaultdict
from pathlib import Path

from price_change_explainer.excel_parsers import parse_price_list_folder
from price_change_explainer.sap_parsers import parse_lfa1
from price_change_explainer.vendor_matching import (
    CONFIRMED_STATUSES,
    VendorMatcher,
    load_aliases,
    match_price_records,
    resolve_alias_file,
    summarize_suppliers,
)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    root_value = os.environ.get("CAPSTONE1_DATA_ROOT")
    if not root_value:
        print("Set CAPSTONE1_DATA_ROOT first, e.g. set CAPSTONE1_DATA_ROOT=..\\Capstone1_student")
        return 1
    root = Path(root_value)
    vendors = parse_lfa1(root / "exports" / "SE16_LFA1.txt")
    records = parse_price_list_folder(root / "company_files" / "price_lists")
    alias_path = resolve_alias_file(root, Path("config") / "vendor_aliases.csv")
    aliases = load_aliases(alias_path)

    matcher = VendorMatcher(vendors, aliases)
    pairs = match_price_records(matcher, records)
    summaries = summarize_suppliers(pairs)

    years: dict[str, set[int]] = defaultdict(set)
    materials: dict[str, set[str]] = defaultdict(set)
    for record, result in pairs:
        key = result.normalized_key or f"<blank>:{record.supplier_name_raw}"
        years[key].add(record.effective_date.year)
        materials[key].add(record.material_id)

    print(f"SAP vendors: {len(vendors)}   Excel records: {len(records)}")
    print(f"Distinct Excel suppliers: {len(summaries)}   Aliases loaded: {len(aliases)}")
    status_counts: dict[str, int] = defaultdict(int)
    for summary in summaries:
        status_counts[summary.status.value] += 1
    for status, count in sorted(status_counts.items()):
        print(f"  {status}: {count}")

    print("\nNOT CONFIRMED (needs your review):")
    for s in summaries:
        if s.status in CONFIRMED_STATUSES:
            continue
        ref = s.first_source_ref
        where = f"{Path(ref.file_path).name} / {ref.sheet} / row {ref.row}" if ref else ""
        print(f"- {s.status.value}: {' | '.join(s.raw_names)}")
        print(f"    records={s.record_count} years={sorted(years[s.normalized_key])}")
        print(f"    materials: {' '.join(sorted(materials[s.normalized_key]))}")
        print(f"    first seen: {where}")
        for c in s.candidates:
            print(f"    closest: {c.vendor_id} {c.canonical_name} (score {c.score:.1f})")

    seen_ids = {s.vendor_id for s in summaries if s.vendor_id}
    print("\nSAP vendors with NO confirmed Excel supplier:")
    for vendor in vendors:
        if vendor.vendor_id not in seen_ids:
            print(f"- {vendor.vendor_id} {vendor.canonical_name}")

    out_dir = Path(".data")
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / "vendor_report.csv"
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "status", "raw_names", "normalized_key", "record_count", "years",
                "vendor_id", "closest_candidates", "first_file", "first_sheet",
                "first_row",
                "materials",
            ]
        )
        for s in summaries:
            ref = s.first_source_ref
            writer.writerow(
                [
                    s.status.value,
                    " | ".join(s.raw_names),
                    s.normalized_key,
                    s.record_count,
                    " ".join(str(y) for y in sorted(years[s.normalized_key])),
                    s.vendor_id or "",
                    " | ".join(f"{c.vendor_id} {c.canonical_name} {c.score:.1f}" for c in s.candidates),
                    Path(ref.file_path).name if ref else "",
                    (ref.sheet or "") if ref else "",
                    ref.row if ref else "",
                    " ".join(sorted(materials[s.normalized_key])),
                ]
            )
    print(f"\nFull report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
