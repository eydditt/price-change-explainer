"""Deterministic classification of supplier-provided price-change reasons.

The classifier preserves original wording. It does not infer a specific cause from
generic, pending, blank, or misspelled supplier text.
"""

import re
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class ReasonClassification:
    status: str
    code: str | None
    original_text: str | None
    display_text: str
    theme: str | None = None
    direction: str | None = None


_BLANK_VALUES = {"", "-", "—", "–", "n/a", "na", "none", "null"}
_EXTERNAL_VALUES = {"see email", "refer to email", "as per email", "see attachment"}
_PENDING_VALUES = {
    "tbc", "to be confirmed", "supplier to revert", "awaiting supplier",
    "chasing, no reply yet", "pending", "new vendor, sample approved?",
    "new supplier - trial quote ?",
}
_VAGUE_VALUES = {
    "price up", "price increase", "increase", "cost up", "supplier said cost up",
    "general cost increase", "cost up across the board", "yearly adjustment",
    "annual increment", "annual price review", "price revision for next year",
    "inflation adjustment", "tariff impact", "fx impact",
}
_THEME_TERMS = {
    "raw_material": ("aluminium", "alu ingot", "steel", "stainless", "nickel", "resin", "copper", "metal", "plastic", "petrochemical", "oil price"),
    "labour": ("labour", "labor", "wage", "minimum wage", "worker"),
    "freight": ("freight", "shipping", "ocean", "container", "red sea"),
    "currency": ("currency", "exchange rate", "fx ", "eur rate", "rmb", "usd stronger"),
    "tax_duty": ("duty", "tariff", "tax"),
    "commercial": ("discount", "promo", "competitive", "commitment", "hold price", "same as last year", "unchanged", "no change"),
}
_UP_TERMS = ("increase", "increased", "up", "higher", "hike", "surge", "stronger", "rise", "raised")
_DOWN_TERMS = ("decrease", "decreased", "down", "lower", "reduced", "reduction", "cheaper", "drop", "discount")
_NO_CHANGE_TERMS = ("unchanged", "no change", "same as last year", "hold price")


def _normalise(value: str | None) -> str:
    text = (value or "").casefold().strip()
    text = re.sub(r"\s+", " ", text)
    return text.rstrip(" ?.!;")


def _theme(text: str) -> str | None:
    for theme, terms in _THEME_TERMS.items():
        if any(term in text for term in terms):
            return theme
    return None


def _direction(text: str) -> str | None:
    # "cannot hold price" means the supplier cannot maintain the old price;
    # it is not a claim that the price is unchanged. Avoid treating the
    # substring "hold price" as a no-change statement when it is negated.
    cannot_hold_price = re.search(
        r"\b(?:cannot|can not|can't|unable to|not able to)\s+hold price\b",
        text,
    ) is not None
    if any(term in text for term in _NO_CHANGE_TERMS) and not cannot_hold_price:
        return "unchanged"
    if any(term in text for term in _UP_TERMS):
        return "up"
    if any(term in text for term in _DOWN_TERMS):
        return "down"
    return None


def classify_reason(
    reason_raw: str | None,
    *,
    old_price: Decimal | None = None,
    new_price: Decimal | None = None,
) -> ReasonClassification:
    """Classify a raw reason without rewriting it into a more specific claim."""
    original = reason_raw
    text = _normalise(reason_raw)

    if text in _BLANK_VALUES:
        return ReasonClassification("NO_REASON", "BLANK_REASON", original, "No specific reason recorded")
    if text in _EXTERNAL_VALUES:
        return ReasonClassification("UNVERIFIED_REFERENCE", "EXTERNAL_EVIDENCE_REQUIRED", original, "External evidence referenced; not available in the supplied data")
    if text in _PENDING_VALUES:
        return ReasonClassification("PENDING", "PENDING_REASON", original, "Supplier reason is pending")
    if text in _VAGUE_VALUES or text in {"annual price review", "annual review", "price revision"}:
        return ReasonClassification("VAGUE", "VAGUE_REASON", original, "No specific reason recorded")

    theme = _theme(text)
    stated_direction = _direction(text)
    actual_direction = None
    if old_price is not None and new_price is not None:
        if new_price > old_price:
            actual_direction = "up"
        elif new_price < old_price:
            actual_direction = "down"
        else:
            actual_direction = "unchanged"

    contradictory = (
        actual_direction is not None
        and stated_direction is not None
        and stated_direction != actual_direction
    )
    if contradictory:
        return ReasonClassification(
            "CONTRADICTORY", "REASON_DIRECTION_CONFLICT", original,
            "Supplier wording conflicts with the recorded price movement",
            theme=theme, direction=stated_direction,
        )

    if theme is None:
        if stated_direction:
            return ReasonClassification(
                "VAGUE", "VAGUE_REASON", original, "No specific reason recorded",
                direction=stated_direction,
            )
        return ReasonClassification("UNCLASSIFIED", "REASON_UNCLASSIFIED", original, "Supplier wording retained; theme not classified")

    return ReasonClassification(
        "SPECIFIC", None, original, original or "No specific reason recorded",
        theme=theme, direction=stated_direction,
    )
