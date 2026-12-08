"""Safe, read-only parsers for the company Excel workbooks."""

from __future__ import annotations

import os
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.worksheet import Worksheet

from .models import (
    OldBomLine,
    OldProductCosting,
    SourceRef,
    SupplierPriceRecord,
)
from .sap_parsers import DataFormatError, normalize_sap_id

DEFAULT_MAX_WORKBOOK_BYTES = 10 * 1024 * 1024
MAX_EXPANDED_WORKBOOK_BYTES = 50 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 2_000
MAX_SHEET_CELLS = 250_000
MATERIAL_FILE_PATTERN = re.compile(r"^PriceList_(\d{6})_.*\.xlsx$", re.IGNORECASE)
NO_REPLY_FILL = "FFF2CC"


class FormulaCellError(DataFormatError):
    """Raised when an input workbook contains a formula cell."""


def _source_name(path: Path, source_name: str | None) -> str:
    return source_name or path.name


def _load_safe_workbook(path: Path, max_bytes: int):
    if path.suffix.lower() != ".xlsx":
        raise DataFormatError(f"Unsupported workbook type: {path.suffix or '<none>'}")
    try:
        with path.open("rb") as handle:
            size = os.fstat(handle.fileno()).st_size
            if size > max_bytes:
                raise DataFormatError(f"Workbook {path.name} is {size} bytes; limit is {max_bytes} bytes")
            with ZipFile(handle) as archive:
                members = archive.infolist()
                if len(members) > MAX_ARCHIVE_MEMBERS or (
                    sum(member.file_size for member in members) > MAX_EXPANDED_WORKBOOK_BYTES
                ):
                    raise DataFormatError(f"Workbook {path.name} exceeds the expanded archive limits")
            handle.seek(0)
            workbook = load_workbook(handle, data_only=False, read_only=False, keep_links=False)
    except DataFormatError:
        raise
    except (BadZipFile, InvalidFileException, KeyError, IndexError, OSError, ParseError,
            RuntimeError, TypeError, ValueError) as exc:
        raise DataFormatError(f"Malformed or unreadable workbook: {path.name}") from exc

    if sum(sheet.max_row * sheet.max_column for sheet in workbook.worksheets) > MAX_SHEET_CELLS:
        workbook.close()
        raise DataFormatError(f"Workbook {path.name} exceeds the worksheet size limit")
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    workbook.close()
                    raise FormulaCellError(
                        f"{path.name} contains formula cells ({sheet.title}!{cell.coordinate}); input is rejected"
                    )
    return workbook


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _decimal(value: object, *, allow_blank: bool = False) -> Decimal | None:
    if value is None or _text(value) == "":
        if allow_blank:
            return None
        raise DataFormatError("Required decimal value is blank")
    if isinstance(value, bool):
        raise DataFormatError(f"Boolean is not a price: {value!r}")
    if isinstance(value, (int, float, Decimal)):
        result = Decimal(str(value))
        if not result.is_finite():
            raise DataFormatError(f"Invalid decimal value {value!r}")
        return result
    cleaned = _text(value)
    match = re.fullmatch(r"(?:[A-Za-z]{3}\s+)?(-?\d+(?:[.,]\d+)?)", cleaned)
    if not match:
        raise DataFormatError(f"Invalid decimal value {value!r}")
    try:
        return Decimal(match.group(1).replace(",", "."))
    except InvalidOperation as exc:
        raise DataFormatError(f"Invalid decimal value {value!r}") from exc


def _date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        cleaned = value.strip()
        for pattern in ("%d-%b-%y", "%d-%b-%Y", "%d/%m/%Y", "%d/%m/%y"):
            try:
                return datetime.strptime(cleaned, pattern).date()
            except ValueError:
                continue
    raise DataFormatError(f"Invalid or ambiguous date {value!r}")


def _try_date(value: object) -> date | None:
    try:
        return _date(value)
    except DataFormatError:
        return None


def _is_no_reply_row(sheet: Worksheet, row_number: int) -> bool:
    for cell in sheet[row_number]:
        if cell.fill.fill_type:
            color = str(cell.fill.fgColor.rgb).upper()
            if color.endswith(NO_REPLY_FILL):
                return True
    return False


def _find_header(sheet: Worksheet) -> tuple[int, str, dict[str, int]] | None:
    for row_number in range(1, min(sheet.max_row, 12) + 1):
        values = [_text(sheet.cell(row_number, column).value).lower() for column in range(1, sheet.max_column + 1)]

        if values[:5] == ["date", "supplier", "cur", "price", "why"]:
            return row_number, "A", {
                "date": 1,
                "supplier": 2,
                "currency": 3,
                "price": 4,
                "reason": 5,
            }
        if "eff. date" in values and "supplier name" in values and "unit price" in values:
            return row_number, "B", {
                "date": values.index("eff. date") + 1,
                "supplier": values.index("supplier name") + 1,
                "currency": values.index("ccy") + 1,
                "per": values.index("uom qty") + 1,
                "price": values.index("unit price") + 1,
                "reason": values.index("supplier remarks") + 1,
            }
        if values and values[0] == "supplier" and "effective" in values and "new price" in values:
            return row_number, "C", {
                "supplier": 1,
                "date": values.index("effective") + 1,
                "currency": values.index("cur") + 1,
                "per": values.index("per") + 1,
                "old": values.index("old price") + 1,
                "price": values.index("new price") + 1,
                "reason": values.index("reason (supplier)") + 1,
            }
        if "no." in values and "vendor" in values and "after" in values:
            return row_number, "D", {
                "date": values.index("date") + 1,
                "supplier": values.index("vendor") + 1,
                "currency": values.index("curr") + 1,
                "old": values.index("before") + 1,
                "price": values.index("after") + 1,
                "reason": values.index("remarks") + 1,
            }
    return None


def _find_price_sheet(workbook) -> tuple[Worksheet, int, str, dict[str, int]]:
    matches: list[tuple[Worksheet, int, str, dict[str, int]]] = []
    for sheet in workbook.worksheets:
        found = _find_header(sheet)
        if found:
            header_row, layout, columns = found
            matches.append((sheet, header_row, layout, columns))
    if not matches:
        raise DataFormatError("No supported price-list header was found")
    if len(matches) > 1:
        names = ", ".join(match[0].title for match in matches)
        raise DataFormatError(f"Multiple possible price-list sheets found: {names}")
    return matches[0]


def _cell(sheet: Worksheet, row_number: int, columns: dict[str, int], name: str) -> Cell:
    return sheet.cell(row_number, columns[name])


def _price_per(value: object) -> tuple[Decimal | None, tuple[str, ...]]:
    if value is None or _text(value) == "":
        return None, ()
    try:
        parsed = _decimal(value)
    except DataFormatError:
        return None, ("MALFORMED_PRICE_PER",)
    if parsed is None or parsed <= 0:
        return None, ("MALFORMED_PRICE_PER",)
    return parsed, ()


def parse_price_list_workbook(
    path: str | Path,
    *,
    source_name: str | None = None,
    max_bytes: int = DEFAULT_MAX_WORKBOOK_BYTES,
) -> list[SupplierPriceRecord]:
    file_path = Path(path)
    match = MATERIAL_FILE_PATTERN.fullmatch(file_path.name)
    if not match:
        raise DataFormatError(f"Cannot determine material ID from {file_path.name}")
    material_id = normalize_sap_id(match.group(1))
    source = _source_name(file_path, source_name)
    workbook = _load_safe_workbook(file_path, max_bytes)
    try:
        sheet, header_row, layout, columns = _find_price_sheet(workbook)
        records: list[SupplierPriceRecord] = []
        last_supplier = ""
        for row_number in range(header_row + 1, sheet.max_row + 1):
            effective_date = _try_date(_cell(sheet, row_number, columns, "date").value)
            if effective_date is None:
                continue

            supplier = _text(_cell(sheet, row_number, columns, "supplier").value)
            if supplier:
                last_supplier = supplier
            elif layout == "C":
                supplier = last_supplier
            if not supplier:
                raise DataFormatError(
                    f"{source}:{sheet.title}:{row_number}: supplier is blank"
                )

            flags: list[str] = []
            price_cell = _cell(sheet, row_number, columns, "price")
            try:
                price = _decimal(price_cell.value, allow_blank=True)
            except DataFormatError:
                price = None
                flags.append("MALFORMED_PRICE")
            if price is None:
                flags.append("MISSING_PRICE")

            old_price = None
            if "old" in columns:
                try:
                    old_price = _decimal(
                        _cell(sheet, row_number, columns, "old").value,
                        allow_blank=True,
                    )
                except DataFormatError:
                    flags.append("MALFORMED_OLD_PRICE")

            price_per = None
            if "per" in columns:
                price_per, per_flags = _price_per(
                    _cell(sheet, row_number, columns, "per").value
                )
                flags.extend(per_flags)

            reason = _text(_cell(sheet, row_number, columns, "reason").value) or None
            if reason is None:
                flags.append("BLANK_REASON")
            no_reply = _is_no_reply_row(sheet, row_number)
            if no_reply:
                flags.append("NO_REPLY")

            records.append(
                SupplierPriceRecord(
                    material_id=material_id,
                    supplier_name_raw=supplier,
                    effective_date=effective_date,
                    currency=_text(
                        _cell(sheet, row_number, columns, "currency").value
                    ).upper(),
                    price=price,
                    price_per=price_per,
                    old_price=old_price,
                    reason_raw=reason,
                    layout=layout,
                    is_no_reply=no_reply,
                    quality_flags=tuple(dict.fromkeys(flags)),
                    source_ref=SourceRef(source, row_number, sheet=sheet.title),
                )
            )
        if not records:
            raise DataFormatError(f"{source}: no price records found")
        return records
    finally:
        workbook.close()


def parse_price_list_folder(
    folder: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_WORKBOOK_BYTES,
) -> list[SupplierPriceRecord]:
    root = Path(folder)
    files = sorted(root.glob("*.xlsx"))
    if not files:
        raise DataFormatError(f"No .xlsx price lists found in {root}")
    records: list[SupplierPriceRecord] = []
    for path in files:
        records.extend(
            parse_price_list_workbook(
                path,
                source_name=f"price_lists/{path.name}",
                max_bytes=max_bytes,
            )
        )
    return records


def _component_id(value: object) -> str | None:
    cleaned = _text(value)
    if not re.fullmatch(r"100\d{3}", cleaned):
        return None
    return normalize_sap_id(cleaned)


def parse_old_bom_workbook(
    path: str | Path,
    *,
    source_name: str | None = None,
    max_bytes: int = DEFAULT_MAX_WORKBOOK_BYTES,
) -> OldProductCosting:
    file_path = Path(path)
    source = _source_name(file_path, source_name)
    workbook = _load_safe_workbook(file_path, max_bytes)
    try:
        if "Costing FY2025" not in workbook.sheetnames:
            raise DataFormatError(f"{source}: missing 'Costing FY2025' sheet")
        sheet = workbook["Costing FY2025"]
        product_id = normalize_sap_id(_text(sheet["C2"].value))
        product_description = _text(sheet["F2"].value)
        costing_date = _date(sheet["G3"].value)
        lines: list[OldBomLine] = []
        material_cost = None
        product_cost = None

        for row_number in range(1, sheet.max_row + 1):
            label = _text(sheet.cell(row_number, 1).value)
            if label == "TOTAL MATERIAL COST":
                material_cost = _decimal(sheet.cell(row_number, 13).value)
            elif label == "TOTAL PRODUCT COST":
                product_cost = _decimal(sheet.cell(row_number, 13).value)

            component_id = _component_id(sheet.cell(row_number, 2).value)
            if component_id is None:
                continue
            lines.append(
                OldBomLine(
                    product_id=product_id,
                    item_number=label,
                    component_id=component_id,
                    component_description=_text(sheet.cell(row_number, 3).value),
                    quantity=_decimal(sheet.cell(row_number, 4).value),
                    unit=_text(sheet.cell(row_number, 5).value),
                    unit_cost_myr=_decimal(sheet.cell(row_number, 12).value),
                    extended_cost_myr=_decimal(sheet.cell(row_number, 13).value),
                    source_ref=SourceRef(source, row_number, sheet=sheet.title),
                )
            )

        if material_cost is None or product_cost is None:
            raise DataFormatError(f"{source}: required total rows are missing")
        if not lines:
            raise DataFormatError(f"{source}: no old BOM component rows found")
        return OldProductCosting(
            product_id=product_id,
            product_description=product_description,
            costing_date=costing_date,
            material_cost_myr=material_cost,
            product_cost_myr=product_cost,
            lines=tuple(lines),
            source_ref=SourceRef(source, 1, sheet=sheet.title),
        )
    finally:
        workbook.close()


def parse_old_bom_folder(
    folder: str | Path,
    *,
    max_bytes: int = DEFAULT_MAX_WORKBOOK_BYTES,
) -> list[OldProductCosting]:
    root = Path(folder)
    files = sorted(root.glob("*.xlsx"))
    if not files:
        raise DataFormatError(f"No .xlsx old BOM files found in {root}")
    return [
        parse_old_bom_workbook(
            path,
            source_name=f"Old Product Bom/{path.name}",
            max_bytes=max_bytes,
        )
        for path in files
    ]
