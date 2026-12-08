from decimal import Decimal

from price_change_explainer.reason_classifier import classify_reason


def test_blank_and_placeholder_reasons_do_not_become_causes():
    for value in (None, "", "-", "—"):
        result = classify_reason(value)
        assert result.status == "NO_REASON"
        assert result.code == "BLANK_REASON"
        assert result.display_text == "No specific reason recorded"


def test_vague_and_external_reasons_are_not_promoted_to_facts():
    vague = classify_reason("price up")
    external = classify_reason("see email")
    assert vague.code == "VAGUE_REASON"
    assert vague.status == "VAGUE"
    assert external.code == "EXTERNAL_EVIDENCE_REQUIRED"
    assert external.status == "UNVERIFIED_REFERENCE"


def test_specific_reason_preserves_original_supplier_wording():
    result = classify_reason("Aluminium price increase")
    assert result.status == "SPECIFIC"
    assert result.theme == "raw_material"
    assert result.original_text == "Aluminium price increase"
    assert result.display_text == "Aluminium price increase"


def test_direction_conflict_is_flagged_not_silently_rewritten():
    result = classify_reason(
        "Raw material price down",
        old_price=Decimal("10.00"),
        new_price=Decimal("12.00"),
    )
    assert result.code == "REASON_DIRECTION_CONFLICT"
    assert result.status == "CONTRADICTORY"


def test_generic_annual_review_is_vague():
    assert classify_reason("Annual price review").code == "VAGUE_REASON"


def test_cannot_hold_price_is_not_misclassified_as_unchanged():
    result = classify_reason(
        "Copper cost surge, cannot hold price",
        old_price=Decimal("10.00"),
        new_price=Decimal("12.00"),
    )
    assert result.code is None
    assert result.status == "SPECIFIC"
    assert result.direction == "up"


def test_hold_price_without_negation_can_mean_unchanged():
    result = classify_reason(
        "We will hold price",
        old_price=Decimal("10.00"),
        new_price=Decimal("10.00"),
    )
    assert result.code is None
    assert result.status == "SPECIFIC"
    assert result.direction == "unchanged"



def test_direction_alone_does_not_establish_a_reason():
    assert classify_reason("We have raised the price").status == "VAGUE"
