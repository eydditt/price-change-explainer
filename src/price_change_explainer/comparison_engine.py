"""Deterministic FY2025-to-FY2026 product BOM comparison.

All monetary calculations use Decimal and SAP's costed BOM remains the
authority for FY2026 component costs. Supplier price-list remarks are linked as
evidence only; they do not override SAP cost values.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .models import (
    CurrentCostedBomLine,
    OldProductCosting,
    SourceRef,
    SupplierPriceRecord,
)
from .reason_classifier import ReasonClassification, classify_reason
from .vendor_matching import VendorMatcher, VendorMatchResult


@dataclass(frozen=True, slots=True)
class SupplierRemarkEvidence:
    supplier_name: str
    vendor_id: str | None
    match_status: str
    effective_date: date
    currency: str
    price: Decimal | None
    price_per: Decimal | None
    original_reason: str | None
    reason_status: str
    reason_code: str | None
    reason_display: str
    reason_theme: str | None
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class ComponentComparison:
    component_id: str
    component_description: str
    item_number: str
    unit: str
    old_quantity: Decimal | None
    current_quantity: Decimal | None
    old_unit_cost_myr: Decimal | None
    current_unit_cost_myr: Decimal | None
    old_extended_cost_myr: Decimal
    current_extended_cost_myr: Decimal
    delta_myr: Decimal
    contribution_percent: Decimal | None
    movement: str
    old_source_ref: SourceRef | None
    current_source_ref: SourceRef | None
    supplier_remarks: tuple[SupplierRemarkEvidence, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ProductComparison:
    product_id: str
    product_description: str
    old_costing_date: date
    old_material_cost_myr: Decimal
    current_material_cost_myr: Decimal
    delta_myr: Decimal
    change_percent: Decimal | None
    components: tuple[ComponentComparison, ...]
    warnings: tuple[str, ...]
    old_source_ref: SourceRef
    current_source_refs: tuple[SourceRef, ...]

    @property
    def changed_components(self) -> tuple[ComponentComparison, ...]:
        return tuple(
            component for component in self.components
            if component.movement != "UNCHANGED"
        )

    @property
    def increases(self) -> tuple[ComponentComparison, ...]:
        return tuple(c for c in self.components if c.delta_myr > 0)

    @property
    def decreases(self) -> tuple[ComponentComparison, ...]:
        return tuple(c for c in self.components if c.delta_myr < 0)


def _unique_by_component(lines: Iterable, *, source_label: str) -> dict[str, object]:
    indexed: dict[str, object] = {}
    for line in lines:
        component_id = line.component_id
        if component_id in indexed:
            first = indexed[component_id]
            raise ValueError(
                f"Duplicate component {component_id} in {source_label}: "
                f"{first.source_ref.file_path}:{first.source_ref.row} and "
                f"{line.source_ref.file_path}:{line.source_ref.row}"
            )
        indexed[component_id] = line
    return indexed


def _remark_evidence(
    record: SupplierPriceRecord,
    matcher: VendorMatcher | None,
) -> SupplierRemarkEvidence:
    match: VendorMatchResult | None = (
        matcher.match_record(record) if matcher is not None else None
    )
    classification: ReasonClassification = classify_reason(
        record.reason_raw,
        old_price=record.old_price,
        new_price=record.price,
    )
    return SupplierRemarkEvidence(
        supplier_name=record.supplier_name_raw,
        vendor_id=match.vendor_id if match and match.is_confirmed else None,
        match_status=match.status.value if match else "NOT_CHECKED",
        effective_date=record.effective_date,
        currency=record.currency,
        price=record.price,
        price_per=record.price_per,
        original_reason=record.reason_raw,
        reason_status=classification.status,
        reason_code=classification.code,
        reason_display=classification.display_text,
        reason_theme=classification.theme,
        source_ref=record.source_ref,
    )


def compare_product(
    product_id: str,
    old_costings: Sequence[OldProductCosting],
    current_costed_lines: Sequence[CurrentCostedBomLine],
    *,
    supplier_price_records: Sequence[SupplierPriceRecord] = (),
    vendor_matcher: VendorMatcher | None = None,
    remark_year: int = 2026,
) -> ProductComparison:
    """Compare one product's FY2025 old BOM with the authoritative current SAP BOM.

    Components are joined by normalized material ID. Supplier records are attached
    only when they belong to a changed component and their effective date is in
    ``remark_year``. Unconfirmed supplier names remain visible but have no vendor ID.
    """
    product_id = str(product_id).lstrip("0") or "0"
    old_matches = [item for item in old_costings if item.product_id == product_id]
    if len(old_matches) != 1:
        raise ValueError(
            f"Expected exactly one FY2025 old BOM for product {product_id}; "
            f"found {len(old_matches)}"
        )
    old_product = old_matches[0]
    current = [
        line for line in current_costed_lines if line.product_id == product_id
    ]
    if not current:
        raise ValueError(f"No current SAP costed-BOM lines for product {product_id}")

    old_by_id = _unique_by_component(
        old_product.lines, source_label=f"old BOM product {product_id}"
    )
    current_by_id = _unique_by_component(
        current, source_label=f"current SAP BOM product {product_id}"
    )
    all_component_ids = sorted(set(old_by_id) | set(current_by_id))

    remarks_by_material: dict[str, list[SupplierPriceRecord]] = defaultdict(list)
    for record in supplier_price_records:
        if record.effective_date.year == remark_year:
            remarks_by_material[record.material_id].append(record)

    old_total = sum(
        (line.extended_cost_myr for line in old_product.lines), Decimal(0)
    )
    current_total = sum(
        (line.extended_cost_myr for line in current), Decimal(0)
    )
    net_delta = current_total - old_total
    change_percent = (
        net_delta / old_total * Decimal(100) if old_total != 0 else None
    )

    components: list[ComponentComparison] = []
    product_warnings: list[str] = []
    if old_total != old_product.material_cost_myr:
        product_warnings.append(
            "OLD_BOM_LINE_SUM_DIFFERS_FROM_REPORTED_MATERIAL_COST"
        )

    for component_id in all_component_ids:
        old_line = old_by_id.get(component_id)
        current_line = current_by_id.get(component_id)
        old_ext = (
            old_line.extended_cost_myr if old_line is not None else Decimal(0)
        )
        current_ext = (
            current_line.extended_cost_myr
            if current_line is not None else Decimal(0)
        )
        delta = current_ext - old_ext

        if old_line is None:
            movement = "ADDED"
        elif current_line is None:
            movement = "REMOVED"
        elif delta > 0:
            movement = "INCREASE"
        elif delta < 0:
            movement = "DECREASE"
        else:
            movement = "UNCHANGED"

        component_warnings: list[str] = []
        if old_line is not None and current_line is not None:
            if old_line.quantity != current_line.quantity:
                component_warnings.append("BOM_QUANTITY_CHANGED")
            if old_line.unit != current_line.unit:
                component_warnings.append("BOM_UNIT_CHANGED")

        evidence: tuple[SupplierRemarkEvidence, ...] = ()
        if movement != "UNCHANGED":
            evidence = tuple(
                _remark_evidence(record, vendor_matcher)
                for record in sorted(
                    remarks_by_material.get(component_id, []),
                    key=lambda item: (
                        item.effective_date,
                        item.supplier_name_raw.casefold(),
                        item.source_ref.row,
                    ),
                )
            )
            if not evidence:
                component_warnings.append("NO_2026_SUPPLIER_REMARK_FOUND")
            if any(item.vendor_id is None for item in evidence):
                component_warnings.append("UNMATCHED_OR_UNCONFIRMED_SUPPLIER")

        contribution = (
            delta / net_delta * Decimal(100)
            if net_delta != 0 else None
        )
        representative = current_line or old_line
        components.append(
            ComponentComparison(
                component_id=component_id,
                component_description=representative.component_description,
                item_number=(
                    current_line.item_number if current_line is not None
                    else old_line.item_number
                ),
                unit=representative.unit,
                old_quantity=old_line.quantity if old_line is not None else None,
                current_quantity=(
                    current_line.quantity if current_line is not None else None
                ),
                old_unit_cost_myr=(
                    old_line.unit_cost_myr if old_line is not None else None
                ),
                current_unit_cost_myr=(
                    current_line.unit_cost_myr if current_line is not None else None
                ),
                old_extended_cost_myr=old_ext,
                current_extended_cost_myr=current_ext,
                delta_myr=delta,
                contribution_percent=contribution,
                movement=movement,
                old_source_ref=old_line.source_ref if old_line is not None else None,
                current_source_ref=(
                    current_line.source_ref if current_line is not None else None
                ),
                supplier_remarks=evidence,
                warnings=tuple(component_warnings),
            )
        )

    if sum((item.delta_myr for item in components), Decimal(0)) != net_delta:
        raise AssertionError("Component deltas do not reconcile to product delta")

    return ProductComparison(
        product_id=product_id,
        product_description=current[0].product_description,
        old_costing_date=old_product.costing_date,
        old_material_cost_myr=old_total,
        current_material_cost_myr=current_total,
        delta_myr=net_delta,
        change_percent=change_percent,
        components=tuple(components),
        warnings=tuple(product_warnings),
        old_source_ref=old_product.source_ref,
        current_source_refs=tuple(line.source_ref for line in current),
    )


def compare_all_products(
    old_costings: Sequence[OldProductCosting],
    current_costed_lines: Sequence[CurrentCostedBomLine],
    *,
    supplier_price_records: Sequence[SupplierPriceRecord] = (),
    vendor_matcher: VendorMatcher | None = None,
    remark_year: int = 2026,
) -> list[ProductComparison]:
    """Compare every product present in both old and current BOM sources."""
    old_ids = {item.product_id for item in old_costings}
    current_ids = {line.product_id for line in current_costed_lines}
    if old_ids != current_ids:
        raise ValueError(
            "Old/current product sets differ: "
            f"old-only={sorted(old_ids - current_ids)}, "
            f"current-only={sorted(current_ids - old_ids)}"
        )
    return [
        compare_product(
            product_id,
            old_costings,
            current_costed_lines,
            supplier_price_records=supplier_price_records,
            vendor_matcher=vendor_matcher,
            remark_year=remark_year,
        )
        for product_id in sorted(old_ids)
    ]
