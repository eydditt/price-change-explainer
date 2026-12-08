"""Deterministic data-quality checks for Scenario 1 source records."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .models import (
    CurrentBomLine,
    ExchangeRate,
    Material,
    SapPriceCondition,
    SourceRef,
    SupplierPriceRecord,
)
from .reason_classifier import ReasonClassification, classify_reason
from .vendor_matching import VendorMatcher, VendorMatchResult


@dataclass(frozen=True, slots=True)
class DataQualityIssue:
    code: str
    severity: str
    message: str
    related_record_ids: tuple[str, ...]
    source_refs: tuple[SourceRef, ...]


@dataclass(frozen=True, slots=True)
class AnalysedSupplierRecord:
    record: SupplierPriceRecord
    reason: ReasonClassification


def _record_id(record: SupplierPriceRecord) -> str:
    ref = record.source_ref
    sheet = ref.sheet or ""
    return f"{ref.file_path}:{sheet}:{ref.row}"


def _issue(
    code: str,
    severity: str,
    message: str,
    records: Sequence[SupplierPriceRecord],
) -> DataQualityIssue:
    refs = tuple(dict.fromkeys(record.source_ref for record in records))
    ids = tuple(_record_id(record) for record in records)
    return DataQualityIssue(code, severity, message, ids, refs)


def _rate_to_myr(
    currency: str, on_date: date, rates: Sequence[ExchangeRate]
) -> Decimal | None:
    currency = currency.upper()
    if currency == "MYR":
        return Decimal(1)
    candidates = [
        rate for rate in rates
        if rate.from_currency.upper() == currency
        and rate.to_currency.upper() == "MYR"
        and rate.valid_from <= on_date
        and rate.from_factor > 0
        and rate.to_factor > 0
    ]
    if not candidates:
        # Support an explicitly supplied inverse quote; never guess a rate.
        inverse = [
            rate for rate in rates
            if rate.from_currency.upper() == "MYR"
            and rate.to_currency.upper() == currency
            and rate.valid_from <= on_date
            and rate.rate != 0
            and rate.from_factor > 0
            and rate.to_factor > 0
        ]
        if not inverse:
            return None
        selected = max(inverse, key=lambda rate: rate.valid_from)
        return (selected.to_factor / selected.from_factor) / selected.rate
    selected = max(candidates, key=lambda rate: rate.valid_from)
    return selected.rate * selected.to_factor / selected.from_factor


def analyse_reasons(
    records: Iterable[SupplierPriceRecord],
) -> list[AnalysedSupplierRecord]:
    """Return a classification for every record while preserving raw source text."""
    return [
        AnalysedSupplierRecord(
            record,
            classify_reason(
                record.reason_raw, old_price=record.old_price, new_price=record.price
            ),
        )
        for record in records
    ]


def detect_reason_issues(
    records: Iterable[SupplierPriceRecord],
) -> list[DataQualityIssue]:
    issues: list[DataQualityIssue] = []
    for analysed in analyse_reasons(records):
        classification = analysed.reason
        if classification.code in {"BLANK_REASON", "VAGUE_REASON", "PENDING_REASON", "EXTERNAL_EVIDENCE_REQUIRED", "REASON_DIRECTION_CONFLICT", "REASON_UNCLASSIFIED"}:
            severity = "HIGH" if classification.code in {"BLANK_REASON", "REASON_DIRECTION_CONFLICT"} else "MEDIUM"
            issues.append(_issue(
                classification.code, severity,
                f"{classification.display_text}. Original supplier wording: {classification.original_text!r}",
                [analysed.record],
            ))
    return issues


def detect_parser_flag_issues(
    records: Iterable[SupplierPriceRecord],
) -> list[DataQualityIssue]:
    issues: list[DataQualityIssue] = []
    for record in records:
        for flag in record.quality_flags:
            # BLANK_REASON is classified by detect_reason_issues below. Emitting
            # the parser flag as well would count the same source row twice.
            if flag == "BLANK_REASON":
                continue
            severity = "HIGH" if flag in {"MALFORMED_PRICE", "MISSING_PRICE", "MALFORMED_OLD_PRICE"} else "MEDIUM"
            issues.append(_issue(flag, severity, f"Parser reported {flag}", [record]))
        if record.is_no_reply and "NO_REPLY" not in record.quality_flags:
            issues.append(_issue("NO_REPLY", "MEDIUM", "Workbook indicates supplier has not replied", [record]))
    return issues


def detect_unmatched_suppliers(
    records: Iterable[SupplierPriceRecord],
    matcher: VendorMatcher,
) -> list[DataQualityIssue]:
    issues: list[DataQualityIssue] = []
    for record in records:
        match = matcher.match_record(record)
        if not match.is_confirmed:
            code = "SUPPLIER_NOT_IN_SAP" if match.status.value == "UNMATCHED" else "SUPPLIER_MATCH_REVIEW"
            issues.append(_issue(
                code, "HIGH" if code == "SUPPLIER_NOT_IN_SAP" else "MEDIUM",
                f"Supplier {record.supplier_name_raw!r} is {match.status.value}; no automatic vendor assignment was made",
                [record],
            ))
    return issues


def detect_unmatched_materials(
    records: Iterable[SupplierPriceRecord],
    materials: Iterable[Material | str],
) -> list[DataQualityIssue]:
    known = {
        item.material_id if isinstance(item, Material) else str(item)
        for item in materials
    }
    return [
        _issue("UNMATCHED_MATERIAL", "HIGH", f"Material {record.material_id} is absent from the material master", [record])
        for record in records if record.material_id not in known
    ]



def detect_unused_materials(
    materials: Iterable[Material],
    current_bom_lines: Iterable[CurrentBomLine],
) -> list[DataQualityIssue]:
    """Flag non-finished materials absent from every current product BOM.

    Finished products are excluded because they are BOM parents, not purchased
    components. The source reference points to the material-master row.
    """
    used_component_ids = {line.component_id for line in current_bom_lines}
    return [
        DataQualityIssue(
            "UNUSED_MATERIAL",
            "MEDIUM",
            f"Material {material.material_id} ({material.description}) is present in the material master but is not used by a current product BOM",
            (material.material_id,),
            (material.source_ref,),
        )
        for material in materials
        if material.material_type != "FERT"
        and material.material_id not in used_component_ids
    ]

def detect_missing_fx(
    records: Iterable[SupplierPriceRecord],
    rates: Sequence[ExchangeRate],
) -> list[DataQualityIssue]:
    return [
        _issue("MISSING_FX", "HIGH", f"No applicable {record.currency} to MYR exchange rate on {record.effective_date.isoformat()}", [record])
        for record in records
        if record.currency.upper() != "MYR"
        and _rate_to_myr(record.currency, record.effective_date, rates) is None
    ]


def detect_duplicate_records(
    records: Iterable[SupplierPriceRecord],
) -> list[DataQualityIssue]:
    groups: dict[tuple[object, ...], list[SupplierPriceRecord]] = defaultdict(list)
    for record in records:
        key = (
            record.material_id, record.supplier_name_raw.casefold().strip(),
            record.effective_date, record.currency.upper(), record.price,
            record.price_per, record.reason_raw,
        )
        groups[key].append(record)
    return [
        _issue("DUPLICATE_RECORD", "MEDIUM", f"{len(group)} identical supplier records share material {group[0].material_id} and effective date {group[0].effective_date}", group)
        for group in groups.values() if len(group) > 1
    ]


def detect_overlapping_sap_conditions(
    conditions: Iterable[SapPriceCondition],
) -> list[DataQualityIssue]:
    groups: dict[tuple[str, str], list[SapPriceCondition]] = defaultdict(list)
    for condition in conditions:
        groups[(condition.vendor_id, condition.material_id)].append(condition)
    issues: list[DataQualityIssue] = []
    for (vendor_id, material_id), group in groups.items():
        ordered = sorted(group, key=lambda item: (item.valid_from, item.valid_to, item.source_ref.row))
        for index, left in enumerate(ordered):
            for right in ordered[index + 1:]:
                if right.valid_from > left.valid_to:
                    break
                refs = (left.source_ref, right.source_ref)
                issues.append(DataQualityIssue(
                    "OVERLAPPING_PRICE_CONDITIONS", "HIGH",
                    f"SAP price conditions overlap for vendor {vendor_id}, material {material_id}",
                    (f"{left.source_ref.file_path}:{left.source_ref.row}", f"{right.source_ref.file_path}:{right.source_ref.row}"),
                    refs,
                ))
    return issues


def detect_sap_excel_price_conflicts(
    records: Iterable[SupplierPriceRecord],
    matches: Iterable[tuple[SupplierPriceRecord, VendorMatchResult]],
    conditions: Sequence[SapPriceCondition],
    rates: Sequence[ExchangeRate],
    *,
    tolerance_myr: Decimal = Decimal("0.01"),
) -> list[DataQualityIssue]:
    """Compare supplier offers with active SAP conditions where identity and FX are known.

    Excel layouts without a price-per field use the active SAP condition's
    price-per as an explicit comparison assumption. ``tolerance_myr`` is
    interpreted per SAP pricing unit and scaled to the normalized base unit.
    """
    match_by_record = {id(record): result for record, result in matches}
    issues: list[DataQualityIssue] = []
    for record in records:
        match = match_by_record.get(id(record))
        if match is None or not match.is_confirmed or record.price is None:
            continue
        offer_fx = _rate_to_myr(record.currency, record.effective_date, rates)
        if offer_fx is None:
            continue
        active = [
            condition for condition in conditions
            if condition.vendor_id == match.vendor_id
            and condition.material_id == record.material_id
            and condition.valid_from <= record.effective_date <= condition.valid_to
            and condition.price_per > 0
        ]
        for condition in active:
            sap_fx = _rate_to_myr(condition.currency, record.effective_date, rates)
            if sap_fx is None:
                continue
            # Some supplier workbooks omit price-per and unit columns. In those
            # layouts, compare on the active SAP condition's purchasing unit,
            # but disclose that assumption in the finding. If Excel does supply
            # price-per, normalize both values independently.
            offer_price_per = record.price_per or condition.price_per
            if offer_price_per <= 0:
                continue
            offer_myr = record.price * offer_fx / offer_price_per
            sap_myr = condition.net_price * sap_fx / condition.price_per
            # tolerance_myr is expressed in MYR per SAP pricing unit. Convert
            # it to the normalized MYR-per-base-unit scale before comparison.
            normalized_tolerance = tolerance_myr / condition.price_per
            if abs(offer_myr - sap_myr) > normalized_tolerance:
                refs = (record.source_ref, condition.source_ref)
                unit_basis = (
                    f"assumed SAP price unit ({condition.price_per} {condition.unit})"
                    if record.price_per is None
                    else f"Excel price unit ({record.price_per})"
                )
                issues.append(DataQualityIssue(
                    "PRICE_CONFLICT", "HIGH",
                    f"Supplier Excel offer ({offer_myr} MYR/unit) differs from active SAP condition ({sap_myr} MYR/unit); comparison basis: {unit_basis}",
                    (_record_id(record), f"{condition.source_ref.file_path}:{condition.source_ref.row}"),
                    refs,
                ))
    return issues


def run_data_quality_checks(
    records: Iterable[SupplierPriceRecord],
    *,
    matcher: VendorMatcher | None = None,
    materials: Iterable[Material | str] | None = None,
    exchange_rates: Sequence[ExchangeRate] = (),
    sap_conditions: Sequence[SapPriceCondition] = (),
    current_bom_lines: Iterable[CurrentBomLine] | None = None,
    vendor_matches: Iterable[tuple[SupplierPriceRecord, VendorMatchResult]] | None = None,
) -> list[DataQualityIssue]:
    """Run available checks. Optional master data enables additional cross-source checks."""
    rows = list(records)
    material_rows = list(materials) if materials is not None else None
    bom_rows = list(current_bom_lines) if current_bom_lines is not None else None
    issues = detect_parser_flag_issues(rows)
    issues.extend(detect_reason_issues(rows))
    issues.extend(detect_duplicate_records(rows))
    issues.extend(detect_missing_fx(rows, exchange_rates))
    if matcher is not None:
        issues.extend(detect_unmatched_suppliers(rows, matcher))
    if material_rows is not None:
        issues.extend(detect_unmatched_materials(rows, material_rows))
    if material_rows is not None and bom_rows is not None:
        issues.extend(detect_unused_materials(material_rows, bom_rows))
    if sap_conditions:
        issues.extend(detect_overlapping_sap_conditions(sap_conditions))
    if vendor_matches is not None and sap_conditions:
        issues.extend(detect_sap_excel_price_conflicts(
            rows, list(vendor_matches), sap_conditions, exchange_rates
        ))
    return issues
