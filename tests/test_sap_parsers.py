from datetime import date
from decimal import Decimal

import pytest

from price_change_explainer.sap_parsers import (
    DataFormatError,
    decode_gdatu,
    normalize_sap_id,
    parse_bom_csv,
    parse_costed_bom_csv,
    parse_lfa1,
    parse_mara,
    parse_price_conditions_csv,
    parse_sap_decimal,
    parse_tcurr,
)


def write_text(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8", newline="")
    return path


def test_identifier_and_number_helpers():
    assert normalize_sap_id("000000000000200001") == "200001"
    assert parse_sap_decimal("1,000") == Decimal("1.000")
    assert parse_sap_decimal("1.000") == Decimal(1000)
    assert parse_sap_decimal("1,37-") == Decimal("-1.37")
    assert decode_gdatu("79738998") == date(2026, 10, 1)


def test_invalid_identifier_is_rejected():
    with pytest.raises(DataFormatError):
        normalize_sap_id("ABC-123")


def test_parse_se16_files(tmp_path):
    mara = write_text(
        tmp_path,
        "SE16_MARA.txt",
        "Table:   MARA\nNumber of entries selected:   1\n\n"
        "MATNR\tMTART\tMATKL\tMAKTX\tMEINS\tERSDA\n"
        "000000000000100018\tROH\tMETL\tSAMPLE INSERT\tEA\t20240101\n",
    )
    lfa1 = write_text(
        tmp_path,
        "SE16_LFA1.txt",
        "Table:   LFA1\nNumber of entries selected:   1\n\n"
        "LIFNR\tNAME1\tLAND1\tORT01\tWAERS\n"
        "0000100011\tEXAMPLE PLASTICS CO LTD\tCN\tEXAMPLE CITY\tUSD\n",
    )
    tcurr = write_text(
        tmp_path,
        "SE16_TCURR.txt",
        "Table:   TCURR\nNumber of entries selected:   1\n\n"
        "KURST\tFCURR\tTCURR\tGDATU\tUKURS\tFFACT\tTFACT\n"
        "M\tUSD\tMYR\t79738998\t4.28\t1\t1\n",
    )

    material = parse_mara(mara)[0]
    vendor = parse_lfa1(lfa1)[0]
    rate = parse_tcurr(tcurr)[0]

    assert material.material_id == "100018"
    assert material.source_ref.row == 5
    assert vendor.vendor_id == "100011"
    assert rate.valid_from == date(2026, 10, 1)
    assert rate.rate == Decimal("4.28")


def test_parse_bom_reports_ignores_preamble_and_footers(tmp_path):
    bom = write_text(
        tmp_path,
        "SAP_EXPORT_BOM.csv",
        "Bill of Material Listing - Material/Plant;;;;;;;\n"
        "Plant: 1000;;;;;;;\n"
        ";;;;;;;\n"
        "Product;Product description;Item;Component;Component description;Qty;UoM;Valid from\n"
        "-------;---;---;---;---;---;---;---\n"
        "000000000000200001;SAMPLE COOKER ;0010;000000000000100018;SAMPLE INSERT ;1,000;EA;01.01.2024\n"
        "*;;;Components for product:;1;;;\n",
    )
    costed = write_text(
        tmp_path,
        "SAP_EXPORT_COSTED_BOM.csv",
        "Costed Bill of Material - current prices;;;;;;;;;\n"
        "Product;Product description;Item;Component;Component description;Qty;UoM;Unit cost;Value;Crcy\n"
        "000000000000200001;SAMPLE COOKER ;0080;000000000000100018;SAMPLE INSERT ;1,000;EA;10,91120;10,9112;MYR\n"
        "*;;;;Material cost:;;;;10,9112;MYR\n",
    )

    bom_line = parse_bom_csv(bom)[0]
    costed_line = parse_costed_bom_csv(costed)[0]

    assert bom_line.component_id == "100018"
    assert bom_line.quantity == Decimal("1.000")
    assert bom_line.source_ref.row == 6
    assert costed_line.unit_cost_myr == Decimal("10.91120")
    assert costed_line.extended_cost_myr == Decimal("10.9112")


def test_parse_price_conditions_handles_per_and_trailing_minus(tmp_path):
    path = write_text(
        tmp_path,
        "SAP_EXPORT_PRICE_CONDITIONS.csv",
        "Info record price conditions;;;;;;;;;;\n"
        "Vendor;Vendor name;Material;Material description;Net price;Crcy;Per;UoM;Valid from;Valid to;Chg %\n"
        "0000100005;EXAMPLE COMPONENTS SDN BHD ;000000000000100040;POLYBAG LDPE ;82,14;MYR;1.000;EA;01.01.2026;31.12.9999;4,31-\n",
    )

    condition = parse_price_conditions_csv(path)[0]
    assert condition.vendor_id == "100005"
    assert condition.material_id == "100040"
    assert condition.net_price == Decimal("82.14")
    assert condition.price_per == Decimal(1000)
    assert condition.valid_to == date(9999, 12, 31)
    assert condition.change_percent == Decimal("-4.31")
