from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from price_change_explainer.comparison_engine import (
    compare_all_products,
    compare_product,
)
from price_change_explainer.models import (
    CurrentCostedBomLine,
    OldBomLine,
    OldProductCosting,
    SourceRef,
    SupplierPriceRecord,
)


def ref(path, row, sheet=None):
    return SourceRef(path, row, sheet=sheet)


def old_line(material, value, row, *, qty="1", unit_cost=None):
    extended = Decimal(value)
    quantity = Decimal(qty)
    return OldBomLine(
        product_id="200001",
        item_number=f"00{row}",
        component_id=material,
        component_description=f"Material {material}",
        quantity=quantity,
        unit="EA",
        unit_cost_myr=Decimal(unit_cost) if unit_cost else extended / quantity,
        extended_cost_myr=extended,
        source_ref=ref("OldBOM.xlsx", row, "Costing FY2025"),
    )


def current_line(material, value, row, *, qty="1", unit_cost=None):
    extended = Decimal(value)
    quantity = Decimal(qty)
    return CurrentCostedBomLine(
        product_id="200001",
        product_description="Test product",
        item_number=f"00{row}",
        component_id=material,
        component_description=f"Material {material}",
        quantity=quantity,
        unit="EA",
        unit_cost_myr=Decimal(unit_cost) if unit_cost else extended / quantity,
        extended_cost_myr=extended,
        currency="MYR",
        source_ref=ref("SAP_EXPORT_COSTED_BOM.csv", row),
    )


def old_product(lines, total=None):
    material_total = sum((line.extended_cost_myr for line in lines), Decimal(0))
    return OldProductCosting(
        product_id="200001",
        product_description="Test product",
        costing_date=date(2025, 12, 31),
        material_cost_myr=total or material_total,
        product_cost_myr=material_total * Decimal("1.2"),
        lines=tuple(lines),
        source_ref=ref("OldBOM.xlsx", 1, "Costing FY2025"),
    )


def test_comparison_reconciles_increases_decreases_and_contributions():
    old = old_product([
        old_line("100001", "10.00", 10),
        old_line("100002", "20.00", 11),
    ])
    current = [
        current_line("100001", "12.00", 20),
        current_line("100002", "18.00", 21),
    ]

    result = compare_product("200001", [old], current)

    assert result.old_material_cost_myr == Decimal("30.00")
    assert result.current_material_cost_myr == Decimal("30.00")
    assert result.delta_myr == Decimal("0.00")
    assert result.change_percent == Decimal(0)
    assert result.components[0].movement == "INCREASE"
    assert result.components[0].delta_myr == Decimal("2.00")
    assert result.components[1].movement == "DECREASE"
    assert result.components[1].delta_myr == Decimal("-2.00")
    assert all(c.contribution_percent is None for c in result.components)
    assert result.increases[0].component_id == "100001"
    assert result.decreases[0].component_id == "100002"


def test_comparison_attaches_2026_raw_supplier_remarks_and_source():
    old = old_product([old_line("100018", "9.6545", 30)])
    current = [current_line("100018", "10.9112", 14)]
    record = SupplierPriceRecord(
        material_id="100018",
        supplier_name_raw="Example Plastics",
        effective_date=date(2026, 9, 1),
        currency="USD",
        price=Decimal("2.64"),
        price_per=None,
        old_price=Decimal("2.46"),
        reason_raw="Aluminium price increase",
        layout="A",
        is_no_reply=False,
        quality_flags=(),
        source_ref=ref("price_lists/PriceList_100018.xlsx", 22, "PRICE LIST"),
    )

    result = compare_product(
        "200001", [old], current, supplier_price_records=[record]
    )
    component = result.changed_components[0]

    assert component.delta_myr == Decimal("1.2567")
    assert component.old_source_ref.row == 30
    assert component.current_source_ref.row == 14
    assert len(component.supplier_remarks) == 1
    remark = component.supplier_remarks[0]
    assert remark.original_reason == "Aluminium price increase"
    assert remark.reason_theme == "raw_material"
    assert remark.source_ref.row == 22
    assert remark.vendor_id is None
    assert remark.match_status == "NOT_CHECKED"


def test_blank_reason_is_retained_as_no_specific_reason():
    old = old_product([old_line("100018", "9.00", 30)])
    current = [current_line("100018", "10.00", 14)]
    record = SupplierPriceRecord(
        material_id="100018",
        supplier_name_raw="New Supplier",
        effective_date=date(2026, 2, 1),
        currency="MYR",
        price=Decimal(10),
        price_per=Decimal(1),
        old_price=Decimal(9),
        reason_raw=None,
        layout="A",
        is_no_reply=False,
        quality_flags=("BLANK_REASON",),
        source_ref=ref("price_lists/PriceList_100018.xlsx", 23, "PRICE LIST"),
    )

    result = compare_product(
        "200001", [old], current, supplier_price_records=[record]
    )

    remark = result.changed_components[0].supplier_remarks[0]
    assert remark.reason_status == "NO_REASON"
    assert remark.reason_display == "No specific reason recorded"
    assert remark.original_reason is None


def test_added_and_removed_components_are_explicit():
    old = old_product([
        old_line("100001", "5.00", 10),
        old_line("100002", "7.00", 11),
    ])
    current = [
        current_line("100001", "5.00", 20),
        current_line("100003", "9.00", 21),
    ]

    result = compare_product("200001", [old], current)
    by_id = {item.component_id: item for item in result.components}

    assert by_id["100002"].movement == "REMOVED"
    assert by_id["100002"].delta_myr == Decimal("-7.00")
    assert by_id["100003"].movement == "ADDED"
    assert by_id["100003"].delta_myr == Decimal("9.00")
    assert result.delta_myr == Decimal("2.00")
    assert by_id["100002"].contribution_percent == Decimal("-350.0")
    assert by_id["100003"].contribution_percent == Decimal("450.0")


def test_duplicate_component_ids_are_rejected():
    old = old_product([
        old_line("100001", "5.00", 10),
        old_line("100001", "6.00", 11),
    ])
    current = [current_line("100001", "7.00", 20)]

    with pytest.raises(ValueError, match="Duplicate component"):
        compare_product("200001", [old], current)


def test_all_products_requires_matching_product_sets():
    old = old_product([old_line("100001", "5.00", 10)])
    current = [current_line("100001", "6.00", 20)]
    assert len(compare_all_products([old], current)) == 1

    wrong = replace(current_line("100001", "6.00", 20), product_id="200002")
    with pytest.raises(ValueError, match="product sets differ"):
        compare_all_products([old], [wrong])
