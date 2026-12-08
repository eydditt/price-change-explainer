"""Synthetic vendor-matching checks; these need no lecturer data."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from price_change_explainer.models import SourceRef, SupplierPriceRecord, Vendor
from price_change_explainer.vendor_matching import (
    MatchStatus,
    VendorMatcher,
    load_aliases,
    match_price_records,
    normalize_vendor_name,
    summarize_suppliers,
    unconfirmed_suppliers,
)

REF = SourceRef(file_path="prices.xlsx", row=7, sheet="Sheet1")


def make_vendor(vendor_id: str, name: str) -> Vendor:
    return Vendor(
        vendor_id=vendor_id,
        original_vendor_id=vendor_id.zfill(10),
        canonical_name=name,
        country="MY",
        city="Shah Alam",
        default_currency="MYR",
        source_ref=SourceRef(file_path="LFA1.txt", row=1),
    )


def make_record(name: str, row: int = 1) -> SupplierPriceRecord:
    return SupplierPriceRecord(
        material_id="100018",
        supplier_name_raw=name,
        effective_date=date(2027, 1, 1),
        currency="USD",
        price=Decimal("2.64"),
        price_per=Decimal(1),
        old_price=None,
        reason_raw=None,
        layout="A",
        is_no_reply=False,
        quality_flags=(),
        source_ref=SourceRef(file_path="prices.xlsx", row=row, sheet="Sheet1"),
    )


VENDORS = [
    make_vendor("500001", "Acme Plastics Sdn Bhd"),
    make_vendor("500002", "Dongguan Hengli Electronics Co., Ltd"),
    make_vendor("500003", "Shenzhen Hengli Plastics"),
    make_vendor("500004", "Delta Packaging North"),
    make_vendor("500005", "Delta Packaging South"),
]


def test_normalization_removes_case_punctuation_and_legal_suffix():
    assert normalize_vendor_name("ACME Plastics Sdn. Bhd.") == "acme plastics"
    assert normalize_vendor_name("Smith & Sons Co., Ltd") == "smith and sons"
    assert normalize_vendor_name("Société Générale") == "societe generale"
    assert normalize_vendor_name("   ") == ""
    assert normalize_vendor_name(None) == ""
    assert normalize_vendor_name("Sdn Bhd") == "sdn bhd"


def test_exact_normalized_match_keeps_raw_canonical_and_trace():
    result = VendorMatcher(VENDORS).match("ACME PLASTICS SDN. BHD", REF)
    assert result.status is MatchStatus.MATCHED_EXACT
    assert result.is_confirmed
    assert result.vendor_id == "500001"
    assert result.raw_name == "ACME PLASTICS SDN. BHD"
    assert result.canonical_name == "Acme Plastics Sdn Bhd"
    assert result.source_ref == REF


def test_reviewed_alias_matches():
    matcher = VendorMatcher(VENDORS, {"DG Hengli": "500002"})
    result = matcher.match("dg hengli")
    assert result.status is MatchStatus.MATCHED_ALIAS
    assert result.vendor_id == "500002"


def test_alias_to_unknown_vendor_or_conflicting_alias_is_rejected():
    with pytest.raises(ValueError):
        VendorMatcher(VENDORS, {"Nobody": "999999"})
    with pytest.raises(ValueError):
        VendorMatcher(VENDORS, {"Foo Ltd": "500001", "FOO": "500002"})


def test_fuzzy_hit_is_only_a_suggestion_never_confirmed():
    result = VendorMatcher(VENDORS).match("Shenzhen Hengli Plastic", REF)
    assert result.status is MatchStatus.SUGGESTED
    assert not result.is_confirmed
    assert result.vendor_id is None
    assert result.candidates[0].vendor_id == "500003"
    assert result.source_ref == REF


def test_equally_close_candidates_are_ambiguous():
    result = VendorMatcher(VENDORS).match("Delta Packaging")
    assert result.status is MatchStatus.AMBIGUOUS
    assert result.vendor_id is None
    assert {c.vendor_id for c in result.candidates} == {"500004", "500005"}


def test_duplicate_vendor_master_names_are_ambiguous():
    vendors = [make_vendor("1", "Acme Sdn Bhd"), make_vendor("2", "ACME Berhad")]
    result = VendorMatcher(vendors).match("Acme")
    assert result.status is MatchStatus.AMBIGUOUS
    assert result.note == "DUPLICATE_VENDOR_NAME"


def test_unknown_and_blank_names_are_unmatched():
    matcher = VendorMatcher(VENDORS)
    unknown = matcher.match("Zephyr Quantum Widgets")
    assert unknown.status is MatchStatus.UNMATCHED
    assert unknown.candidates == ()
    blank = matcher.match("")
    assert blank.status is MatchStatus.UNMATCHED
    assert blank.note == "BLANK_NAME"


def test_record_summary_finds_new_suppliers_and_keeps_trace():
    records = [
        make_record("Acme Plastics Sdn Bhd", 1),
        make_record("ACME PLASTICS", 2),
        make_record("Zephyr Quantum Widgets", 3),
        make_record("Zephyr Quantum Widgets", 4),
    ]
    pairs = match_price_records(VendorMatcher(VENDORS), records)
    summaries = summarize_suppliers(pairs)
    assert len(summaries) == 2
    new = unconfirmed_suppliers(summaries)
    assert [s.raw_names for s in new] == [("Zephyr Quantum Widgets",)]
    assert new[0].record_count == 2
    assert new[0].first_source_ref.row == 3


def test_load_aliases_skips_comments(tmp_path: Path):
    path = tmp_path / "aliases.csv"
    path.write_text(
        "# note\nalias,vendor_id\nDG Hengli,500002\n", encoding="utf-8"
    )
    assert load_aliases(path) == {"DG Hengli": "500002"}
