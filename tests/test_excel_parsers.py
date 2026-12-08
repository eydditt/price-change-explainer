from datetime import date, datetime
from decimal import Decimal

import pytest
from openpyxl import Workbook
from openpyxl.styles import PatternFill

from price_change_explainer.excel_parsers import (
    FormulaCellError,
    parse_old_bom_workbook,
    parse_price_list_workbook,
)


def save_price_book(tmp_path, name, header, rows, header_row=4, sheet_name="prices"):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_name
    for column, value in enumerate(header, start=1):
        sheet.cell(header_row, column, value)
    for row_number, values in enumerate(rows, start=header_row + 1):
        for column, value in enumerate(values, start=1):
            sheet.cell(row_number, column, value)
    path = tmp_path / name
    workbook.save(path)
    return path


@pytest.mark.parametrize(
    ("header", "row", "header_row", "expected_layout"),
    [
        (
            ["Date", "Supplier", "Cur", "Price", "Why"],
            [datetime(2026, 1, 1), "Bintang Supplies", "MYR", 2.09, "Volume discount"],
            4,
            "A",
        ),
        (
            [
                "Eff. Date",
                "Supplier Name",
                "Origin",
                "CCY",
                "UOM Qty",
                "Unit Price",
                "chg %",
                "Supplier remarks",
                "Recv",
            ],
            [datetime(2026, 1, 1), "DEMO SUPPLIES SDN BHD", "Local", "MYR", 1, 2.09, None, "Volume discount", None],
            6,
            "B",
        ),
        (
            [
                "Supplier",
                "Local/OS",
                "Effective",
                "Cur",
                "Per",
                "Old Price",
                "New Price",
                "%",
                "Reason (supplier)",
                "Date rec'd",
            ],
            ["DEMO SUPPLIES SDN BHD", "Local", datetime(2026, 1, 1), "MYR", 1, 2.00, 2.09, None, "Volume discount", None],
            5,
            "C",
        ),
        (
            ["No.", "Date", "Vendor", "Curr", "Before", "After", "Chg", "Remarks"],
            [1, datetime(2026, 1, 1), "Bintang Supplies", "MYR", 2.00, 2.09, "+4.5%", "Volume discount"],
            3,
            "D",
        ),
    ],
)
def test_all_four_price_layouts(tmp_path, header, row, header_row, expected_layout):
    path = save_price_book(
        tmp_path,
        "PriceList_100001_PP_HOUSING_UPPER.xlsx",
        header,
        [row],
        header_row,
    )
    record = parse_price_list_workbook(path)[0]

    assert record.layout == expected_layout
    assert record.material_id == "100001"
    assert record.effective_date == date(2026, 1, 1)
    assert record.price == Decimal("2.09")
    assert record.reason_raw == "Volume discount"
    assert record.source_ref.row == header_row + 1


def test_layout_c_forward_fills_supplier_and_flags_no_reply(tmp_path):
    header = [
        "Supplier",
        "Local/OS",
        "Effective",
        "Cur",
        "Per",
        "Old Price",
        "New Price",
        "%",
        "Reason (supplier)",
        "Date rec'd",
    ]
    rows = [
        ["DEMO INDUSTRIES SDN BHD", "Local", datetime(2026, 1, 1), "MYR", 1, 1.0, 1.1, None, "Annual review", None],
        [None, "Local", datetime(2027, 1, 1), "MYR", 1, 1.1, None, None, "TBC", None],
    ]
    path = save_price_book(
        tmp_path,
        "PriceList_100024_POWER_SWITCH_ROCKER.xlsx",
        header,
        rows,
        5,
    )
    workbook = __import__("openpyxl").load_workbook(path)
    sheet = workbook.active
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for cell in sheet[7]:
        cell.fill = yellow
    workbook.save(path)
    workbook.close()

    records = parse_price_list_workbook(path)
    assert records[1].supplier_name_raw == "DEMO INDUSTRIES SDN BHD"
    assert records[1].is_no_reply is True
    assert "MISSING_PRICE" in records[1].quality_flags
    assert "NO_REPLY" in records[1].quality_flags


def test_formula_workbook_is_rejected(tmp_path):
    path = save_price_book(
        tmp_path,
        "PriceList_100001_PP_HOUSING_UPPER.xlsx",
        ["Date", "Supplier", "Cur", "Price", "Why"],
        [[datetime(2026, 1, 1), "Supplier", "MYR", "=1+1", "reason"]],
    )
    with pytest.raises(FormulaCellError):
        parse_price_list_workbook(path)


def test_parse_old_bom(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Costing FY2025"
    sheet["C2"] = 200001
    sheet["F2"] = "SAMPLE COOKER"
    sheet["G3"] = datetime(2025, 12, 31)
    sheet["A9"] = "0010"
    sheet["B9"] = "100018"
    sheet["C9"] = "SAMPLE INSERT"
    sheet["D9"] = 1
    sheet["E9"] = "EA"
    sheet["L9"] = 9.6545
    sheet["M9"] = 9.6545
    sheet["A12"] = "TOTAL MATERIAL COST"
    sheet["M12"] = 9.6545
    sheet["A15"] = "TOTAL PRODUCT COST"
    sheet["M15"] = 11.5854
    path = tmp_path / "OldBOM_FY2025_200001_RICE_COOKER_1.8L.xlsx"
    workbook.save(path)

    costing = parse_old_bom_workbook(path)
    assert costing.product_id == "200001"
    assert costing.material_cost_myr == Decimal("9.6545")
    assert costing.product_cost_myr == Decimal("11.5854")
    assert costing.lines[0].component_id == "100018"
    assert costing.lines[0].source_ref.row == 9



def test_workbook_expansion_limit_and_malformed_input(tmp_path, monkeypatch):
    from price_change_explainer import excel_parsers
    from price_change_explainer.sap_parsers import DataFormatError

    path = tmp_path / "PriceList_100090_SAMPLE.xlsx"
    path.write_bytes(b"invalid workbook")
    with pytest.raises(DataFormatError, match="Malformed"):
        excel_parsers.parse_price_list_workbook(path)

    Workbook().save(path)
    monkeypatch.setattr(excel_parsers, "MAX_EXPANDED_WORKBOOK_BYTES", 1)
    with pytest.raises(DataFormatError, match="expanded archive limits"):
        excel_parsers.parse_price_list_workbook(path)
