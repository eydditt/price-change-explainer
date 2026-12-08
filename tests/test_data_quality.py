from dataclasses import replace
from datetime import date
from decimal import Decimal

from price_change_explainer.data_quality import (
    detect_duplicate_records,
    detect_missing_fx,
    detect_overlapping_sap_conditions,
    detect_unused_materials,
    run_data_quality_checks,
)
from price_change_explainer.models import (
    CurrentBomLine,
    Material,
    SapPriceCondition,
    SourceRef,
    SupplierPriceRecord,
)


def supplier(row=5, reason="price up", *, currency="USD", price=Decimal("2.00")):
    return SupplierPriceRecord(
        material_id="100018",
        supplier_name_raw="Example Supplier",
        effective_date=date(2026, 9, 1),
        currency=currency,
        price=price,
        price_per=Decimal(1),
        old_price=Decimal("1.90"),
        reason_raw=reason,
        layout="A",
        is_no_reply=False,
        quality_flags=(),
        source_ref=SourceRef("price_lists/example.xlsx", row, sheet="prices"),
    )


def sap_condition(row, start, end, price):
    return SapPriceCondition(
        vendor_id="100001",
        vendor_name="Example Supplier",
        material_id="100018",
        material_description="Example",
        net_price=Decimal(price),
        currency="MYR",
        price_per=Decimal(1),
        unit="EA",
        valid_from=date.fromisoformat(start),
        valid_to=date.fromisoformat(end),
        change_percent=None,
        source_ref=SourceRef("SAP_EXPORT_PRICE_CONDITIONS.csv", row),
    )


def test_duplicate_records_are_reported_with_both_source_refs():
    issues = detect_duplicate_records([supplier(5), supplier(9)])
    assert len(issues) == 1
    assert issues[0].code == "DUPLICATE_RECORD"
    assert len(issues[0].source_refs) == 2


def test_missing_foreign_exchange_rate_is_reported():
    issues = detect_missing_fx([supplier()], [])
    assert len(issues) == 1
    assert issues[0].code == "MISSING_FX"


def test_myr_record_does_not_require_exchange_rate():
    assert detect_missing_fx([supplier(currency="MYR")], []) == []


def test_overlapping_sap_conditions_are_reported():
    issues = detect_overlapping_sap_conditions([
        sap_condition(10, "2026-01-01", "2026-09-30", "10.00"),
        sap_condition(11, "2026-09-01", "2026-12-31", "11.00"),
    ])
    assert len(issues) == 1
    assert issues[0].code == "OVERLAPPING_PRICE_CONDITIONS"
    assert len(issues[0].source_refs) == 2


def test_data_quality_runner_flags_vague_reason_and_missing_fx():
    issues = run_data_quality_checks([supplier()])
    codes = {issue.code for issue in issues}
    assert "VAGUE_REASON" in codes
    assert "MISSING_FX" in codes


def test_sap_excel_price_conflict_is_reported_when_vendor_match_and_fx_are_known():
    from types import SimpleNamespace

    from price_change_explainer.data_quality import detect_sap_excel_price_conflicts

    record = supplier(currency="MYR", price=Decimal("12.00"))
    match = SimpleNamespace(is_confirmed=True, vendor_id="100001")
    condition = sap_condition(22, "2026-01-01", "2026-12-31", "10.00")
    issues = detect_sap_excel_price_conflicts(
        [record], [(record, match)], [condition], []
    )
    assert len(issues) == 1
    assert issues[0].code == "PRICE_CONFLICT"
    assert len(issues[0].source_refs) == 2


def test_sap_excel_price_comparison_does_not_guess_missing_fx():
    from types import SimpleNamespace

    from price_change_explainer.data_quality import detect_sap_excel_price_conflicts

    record = supplier(currency="USD", price=Decimal("12.00"))
    match = SimpleNamespace(is_confirmed=True, vendor_id="100001")
    condition = sap_condition(23, "2026-01-01", "2026-12-31", "10.00")
    assert detect_sap_excel_price_conflicts(
        [record], [(record, match)], [condition], []
    ) == []


def test_unused_non_finished_material_is_reported_with_master_source():
    material = Material(
        material_id="100025",
        original_material_id="000000000000100025",
        material_type="ROH",
        material_group="TEST",
        description="Unused test component",
        base_unit="EA",
        created_on=date(2024, 1, 1),
        source_ref=SourceRef("exports/SE16_MARA.txt", 42),
    )
    used_material = Material(
        material_id="100018",
        original_material_id="000000000000100018",
        material_type="ROH",
        material_group="TEST",
        description="Used test component",
        base_unit="EA",
        created_on=date(2024, 1, 1),
        source_ref=SourceRef("exports/SE16_MARA.txt", 43),
    )
    bom_line = CurrentBomLine(
        product_id="200001",
        product_description="Test product",
        item_number="0010",
        component_id="100018",
        component_description="Used test component",
        quantity=Decimal(1),
        unit="EA",
        valid_from=date(2024, 1, 1),
        source_ref=SourceRef("exports/SAP_EXPORT_BOM.csv", 14),
    )

    issues = detect_unused_materials([material, used_material], [bom_line])

    assert len(issues) == 1
    assert issues[0].code == "UNUSED_MATERIAL"
    assert issues[0].related_record_ids == ("100025",)
    assert issues[0].source_refs == (material.source_ref,)



def test_blank_reason_is_not_double_counted_when_parser_flag_exists():
    from price_change_explainer.data_quality import (
        detect_parser_flag_issues,
        detect_reason_issues,
    )

    record = replace(
        supplier(reason=None),
        quality_flags=("BLANK_REASON",),
    )
    combined = detect_parser_flag_issues([record]) + detect_reason_issues([record])
    blank_issues = [issue for issue in combined if issue.code == "BLANK_REASON"]
    assert len(blank_issues) == 1


def test_sap_price_unit_is_used_explicitly_when_excel_omits_price_per():
    from types import SimpleNamespace

    from price_change_explainer.data_quality import detect_sap_excel_price_conflicts

    record = replace(
        supplier(currency="MYR", price=Decimal("82.41")),
        price_per=None,
    )
    match = SimpleNamespace(is_confirmed=True, vendor_id="100001")
    condition = SapPriceCondition(
        vendor_id="100001",
        vendor_name="Example Supplier",
        material_id="100018",
        material_description="Example",
        net_price=Decimal("82.14"),
        currency="MYR",
        price_per=Decimal(1000),
        unit="EA",
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 12, 31),
        change_percent=None,
        source_ref=SourceRef("SAP_EXPORT_PRICE_CONDITIONS.csv", 24),
    )

    issues = detect_sap_excel_price_conflicts(
        [record], [(record, match)], [condition], []
    )

    assert len(issues) == 1
    assert issues[0].code == "PRICE_CONFLICT"
    assert "assumed SAP price unit (1000 EA)" in issues[0].message
