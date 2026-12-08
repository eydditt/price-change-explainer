"""Read-only parsers for the lecturer-provided SAP-style exports."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .models import (
    CurrentBomLine,
    CurrentCostedBomLine,
    ExchangeRate,
    Material,
    SapPriceCondition,
    SourceRef,
    Vendor,
)

MAX_EXPORT_BYTES = 20 * 1024 * 1024


class DataFormatError(ValueError):
    """Raised when a source record cannot be parsed safely."""


def normalize_sap_id(value: str) -> str:
    """Remove SAP display padding while keeping the identifier as text."""
    cleaned = value.strip()
    if not cleaned or not cleaned.isdigit():
        raise DataFormatError(f"Expected a numeric SAP identifier, got {value!r}")
    return cleaned.lstrip("0") or "0"


def parse_sap_decimal(value: str) -> Decimal:
    """Parse SAP report numbers using dot-thousands and comma-decimals.

    Examples: ``1,000`` -> Decimal('1.000'), ``1.000`` -> Decimal('1000'),
    and ``1,37-`` -> Decimal('-1.37').
    """
    cleaned = value.strip()
    if not cleaned:
        raise DataFormatError("A numeric field is blank")
    negative = cleaned.endswith("-")
    if negative:
        cleaned = cleaned[:-1]
    normalized = cleaned.replace(".", "").replace(",", ".")
    try:
        number = Decimal(normalized)
        if not number.is_finite():
            raise InvalidOperation
    except InvalidOperation as exc:
        raise DataFormatError(f"Invalid SAP number {value!r}") from exc
    return -number if negative else number


def parse_sap_date(value: str) -> date:
    try:
        return datetime.strptime(value.strip(), "%d.%m.%Y").date()
    except ValueError as exc:
        raise DataFormatError(f"Invalid SAP date {value!r}") from exc


def decode_gdatu(value: str) -> date:
    """Decode SAP's inverted exchange-rate date."""
    cleaned = value.strip()
    if not cleaned.isdigit():
        raise DataFormatError(f"Invalid GDATU value {value!r}")
    decoded = 99_999_999 - int(cleaned)
    try:
        return datetime.strptime(f"{decoded:08d}", "%Y%m%d").date()
    except ValueError as exc:
        raise DataFormatError(f"GDATU {value!r} does not decode to a date") from exc


def _source_name(path: Path, source_name: str | None) -> str:
    return source_name or path.name


def _read_export(path: Path, suffix: str) -> str:
    if path.suffix.lower() != suffix:
        raise DataFormatError(f"{path.name}: expected a {suffix} export")
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_EXPORT_BYTES + 1)
        if len(raw) > MAX_EXPORT_BYTES:
            raise DataFormatError(f"{path.name}: export exceeds {MAX_EXPORT_BYTES} bytes")
        return raw.decode("utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise DataFormatError(f"{path.name}: unreadable or invalid UTF-8 export") from exc


def _read_se16(
    path: str | Path,
    required_columns: tuple[str, ...],
) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    file_path = Path(path)
    lines = _read_export(file_path, ".txt").splitlines()
    header_index: int | None = None
    header: list[str] = []
    for index, line in enumerate(lines):
        candidate = [part.strip() for part in line.split("\t")]
        if all(column in candidate for column in required_columns):
            header_index = index
            header = candidate
            break
    if header_index is None:
        raise DataFormatError(
            f"{file_path.name}: could not find SE16 columns {required_columns!r}"
        )

    records: list[tuple[int, dict[str, str]]] = []
    for index in range(header_index + 1, len(lines)):
        line = lines[index]
        if not line.strip():
            continue
        values = line.split("\t")
        if len(values) != len(header):
            raise DataFormatError(
                f"{file_path.name}:{index + 1}: expected {len(header)} fields, "
                f"found {len(values)}"
            )
        records.append((index + 1, dict(zip(header, values, strict=True))))
    return header, records


def parse_mara(
    path: str | Path,
    *,
    source_name: str | None = None,
) -> list[Material]:
    file_path = Path(path)
    _, rows = _read_se16(
        file_path,
        ("MATNR", "MTART", "MATKL", "MAKTX", "MEINS", "ERSDA"),
    )
    source = _source_name(file_path, source_name)
    materials: list[Material] = []
    for row_number, row in rows:
        try:
            created_on = datetime.strptime(row["ERSDA"].strip(), "%Y%m%d").date()
        except ValueError as exc:
            raise DataFormatError(
                f"{source}:{row_number}: invalid ERSDA {row['ERSDA']!r}"
            ) from exc
        original_id = row["MATNR"].strip()
        materials.append(
            Material(
                material_id=normalize_sap_id(original_id),
                original_material_id=original_id,
                material_type=row["MTART"].strip(),
                material_group=row["MATKL"].strip(),
                description=row["MAKTX"].strip(),
                base_unit=row["MEINS"].strip(),
                created_on=created_on,
                source_ref=SourceRef(source, row_number),
            )
        )
    return materials


def parse_lfa1(
    path: str | Path,
    *,
    source_name: str | None = None,
) -> list[Vendor]:
    file_path = Path(path)
    _, rows = _read_se16(file_path, ("LIFNR", "NAME1", "LAND1", "ORT01", "WAERS"))
    source = _source_name(file_path, source_name)
    vendors: list[Vendor] = []
    for row_number, row in rows:
        original_id = row["LIFNR"].strip()
        vendors.append(
            Vendor(
                vendor_id=normalize_sap_id(original_id),
                original_vendor_id=original_id,
                canonical_name=row["NAME1"].strip(),
                country=row["LAND1"].strip(),
                city=row["ORT01"].strip(),
                default_currency=row["WAERS"].strip(),
                source_ref=SourceRef(source, row_number),
            )
        )
    return vendors


def parse_tcurr(
    path: str | Path,
    *,
    source_name: str | None = None,
) -> list[ExchangeRate]:
    file_path = Path(path)
    _, rows = _read_se16(
        file_path,
        ("KURST", "FCURR", "TCURR", "GDATU", "UKURS", "FFACT", "TFACT"),
    )
    source = _source_name(file_path, source_name)
    rates: list[ExchangeRate] = []
    for row_number, row in rows:
        try:
            rate = Decimal(row["UKURS"].strip())
            from_factor = Decimal(row["FFACT"].strip())
            to_factor = Decimal(row["TFACT"].strip())
        except InvalidOperation as exc:
            raise DataFormatError(f"{source}:{row_number}: invalid exchange-rate number") from exc
        rates.append(
            ExchangeRate(
                rate_type=row["KURST"].strip(),
                from_currency=row["FCURR"].strip(),
                to_currency=row["TCURR"].strip(),
                valid_from=decode_gdatu(row["GDATU"]),
                rate=rate,
                from_factor=from_factor,
                to_factor=to_factor,
                source_ref=SourceRef(source, row_number),
            )
        )
    return rates


def _csv_rows(path: Path) -> Iterable[tuple[int, list[str]]]:
    rows = csv.reader(io.StringIO(_read_export(path, ".csv"), newline=""), delimiter=";", strict=True)
    try:
        for row in rows:
            yield rows.line_num, row
    except csv.Error as exc:
        raise DataFormatError(f"{path.name}:{rows.line_num}: malformed CSV") from exc


def parse_bom_csv(
    path: str | Path,
    *,
    source_name: str | None = None,
) -> list[CurrentBomLine]:
    file_path = Path(path)
    source = _source_name(file_path, source_name)
    result: list[CurrentBomLine] = []
    for row_number, row in _csv_rows(file_path):
        if not row or not row[0].strip().isdigit() or len(row[0].strip()) != 18:
            continue
        if len(row) < 8:
            raise DataFormatError(f"{source}:{row_number}: incomplete BOM row")
        result.append(
            CurrentBomLine(
                product_id=normalize_sap_id(row[0]),
                product_description=row[1].strip(),
                item_number=row[2].strip(),
                component_id=normalize_sap_id(row[3]),
                component_description=row[4].strip(),
                quantity=parse_sap_decimal(row[5]),
                unit=row[6].strip(),
                valid_from=parse_sap_date(row[7]),
                source_ref=SourceRef(source, row_number),
            )
        )
    if not result:
        raise DataFormatError(f"{source}: no BOM data rows found")
    return result


def parse_costed_bom_csv(
    path: str | Path,
    *,
    source_name: str | None = None,
) -> list[CurrentCostedBomLine]:
    file_path = Path(path)
    source = _source_name(file_path, source_name)
    result: list[CurrentCostedBomLine] = []
    for row_number, row in _csv_rows(file_path):
        if not row or not row[0].strip().isdigit() or len(row[0].strip()) != 18:
            continue
        if len(row) < 10:
            raise DataFormatError(f"{source}:{row_number}: incomplete costed-BOM row")
        result.append(
            CurrentCostedBomLine(
                product_id=normalize_sap_id(row[0]),
                product_description=row[1].strip(),
                item_number=row[2].strip(),
                component_id=normalize_sap_id(row[3]),
                component_description=row[4].strip(),
                quantity=parse_sap_decimal(row[5]),
                unit=row[6].strip(),
                unit_cost_myr=parse_sap_decimal(row[7]),
                extended_cost_myr=parse_sap_decimal(row[8]),
                currency=row[9].strip(),
                source_ref=SourceRef(source, row_number),
            )
        )
    if not result:
        raise DataFormatError(f"{source}: no costed-BOM data rows found")
    return result


def parse_price_conditions_csv(
    path: str | Path,
    *,
    source_name: str | None = None,
) -> list[SapPriceCondition]:
    file_path = Path(path)
    source = _source_name(file_path, source_name)
    result: list[SapPriceCondition] = []
    for row_number, row in _csv_rows(file_path):
        if not row or not row[0].strip().isdigit() or len(row[0].strip()) != 10:
            continue
        if len(row) < 11:
            raise DataFormatError(f"{source}:{row_number}: incomplete price-condition row")
        change = parse_sap_decimal(row[10]) if row[10].strip() else None
        result.append(
            SapPriceCondition(
                vendor_id=normalize_sap_id(row[0]),
                vendor_name=row[1].strip(),
                material_id=normalize_sap_id(row[2]),
                material_description=row[3].strip(),
                net_price=parse_sap_decimal(row[4]),
                currency=row[5].strip(),
                price_per=parse_sap_decimal(row[6]),
                unit=row[7].strip(),
                valid_from=parse_sap_date(row[8]),
                valid_to=parse_sap_date(row[9]),
                change_percent=change,
                source_ref=SourceRef(source, row_number),
            )
        )
    if not result:
        raise DataFormatError(f"{source}: no price-condition data rows found")
    return result
