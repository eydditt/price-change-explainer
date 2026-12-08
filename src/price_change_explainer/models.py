"""Typed records produced by the read-only legacy file parsers."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class SourceRef:
    file_path: str
    row: int
    sheet: str | None = None
    field: str | None = None
    original_value: str | None = None


@dataclass(frozen=True, slots=True)
class Material:
    material_id: str
    original_material_id: str
    material_type: str
    material_group: str
    description: str
    base_unit: str
    created_on: date
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class Vendor:
    vendor_id: str
    original_vendor_id: str
    canonical_name: str
    country: str
    city: str
    default_currency: str
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class ExchangeRate:
    rate_type: str
    from_currency: str
    to_currency: str
    valid_from: date
    rate: Decimal
    from_factor: Decimal
    to_factor: Decimal
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class CurrentBomLine:
    product_id: str
    product_description: str
    item_number: str
    component_id: str
    component_description: str
    quantity: Decimal
    unit: str
    valid_from: date
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class CurrentCostedBomLine:
    product_id: str
    product_description: str
    item_number: str
    component_id: str
    component_description: str
    quantity: Decimal
    unit: str
    unit_cost_myr: Decimal
    extended_cost_myr: Decimal
    currency: str
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class SapPriceCondition:
    vendor_id: str
    vendor_name: str
    material_id: str
    material_description: str
    net_price: Decimal
    currency: str
    price_per: Decimal
    unit: str
    valid_from: date
    valid_to: date
    change_percent: Decimal | None
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class OldBomLine:
    product_id: str
    item_number: str
    component_id: str
    component_description: str
    quantity: Decimal
    unit: str
    unit_cost_myr: Decimal
    extended_cost_myr: Decimal
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class OldProductCosting:
    product_id: str
    product_description: str
    costing_date: date
    material_cost_myr: Decimal
    product_cost_myr: Decimal
    lines: tuple[OldBomLine, ...]
    source_ref: SourceRef


@dataclass(frozen=True, slots=True)
class SupplierPriceRecord:
    material_id: str
    supplier_name_raw: str
    effective_date: date
    currency: str
    price: Decimal | None
    price_per: Decimal | None
    old_price: Decimal | None
    reason_raw: str | None
    layout: str
    is_no_reply: bool
    quality_flags: tuple[str, ...]
    source_ref: SourceRef
