"""Safe vendor matching between Excel supplier names and the SAP vendor master.

Only exact normalized matches and reviewed aliases are ever confirmed.
RapidFuzz is used for suggestions only: a fuzzy hit never sets a vendor id.
"""

import csv
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from rapidfuzz import fuzz, process

from .models import SourceRef, SupplierPriceRecord, Vendor

# Trailing legal-form tokens that do not identify a supplier.
_LEGAL_SUFFIXES: tuple[tuple[str, ...], ...] = (
    ("sdn", "bhd"),
    ("pte", "ltd"),
    ("pvt", "ltd"),
    ("co", "ltd"),
    ("private", "limited"),
    ("bhd",),
    ("berhad",),
    ("ltd",),
    ("limited",),
    ("gmbh",),
    ("inc",),
    ("incorporated",),
    ("corp",),
    ("corporation",),
    ("llc",),
    ("plc",),
    ("pte",),
    ("pvt",),
    ("co",),
    ("company",),
)

_LEGAL_TOKENS = frozenset(token for suffix in _LEGAL_SUFFIXES for token in suffix)


class MatchStatus(StrEnum):
    MATCHED_EXACT = "MATCHED_EXACT"
    MATCHED_ALIAS = "MATCHED_ALIAS"
    SUGGESTED = "SUGGESTED"
    AMBIGUOUS = "AMBIGUOUS"
    UNMATCHED = "UNMATCHED"


CONFIRMED_STATUSES = frozenset(
    {MatchStatus.MATCHED_EXACT, MatchStatus.MATCHED_ALIAS}
)


@dataclass(frozen=True, slots=True)
class VendorCandidate:
    vendor_id: str
    canonical_name: str
    score: float


@dataclass(frozen=True, slots=True)
class VendorMatchResult:
    raw_name: str
    normalized_key: str
    status: MatchStatus
    vendor_id: str | None
    canonical_name: str | None
    score: float | None
    candidates: tuple[VendorCandidate, ...]
    note: str | None
    source_ref: SourceRef | None

    @property
    def is_confirmed(self) -> bool:
        return self.status in CONFIRMED_STATUSES


@dataclass(frozen=True, slots=True)
class SupplierSummary:
    normalized_key: str
    raw_names: tuple[str, ...]
    status: MatchStatus
    vendor_id: str | None
    candidates: tuple[VendorCandidate, ...]
    record_count: int
    first_source_ref: SourceRef | None


def _tokens(raw: str) -> list[str]:
    text = unicodedata.normalize("NFKD", raw.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("&", " and ")
    text = re.sub(r"[\W_]+", " ", text)
    return text.split()


def normalize_vendor_name(raw: str | None) -> str:
    """Return a comparison key: lower case, no punctuation, no legal suffix."""
    if not raw:
        return ""
    tokens = _tokens(raw)
    stripped = list(tokens)
    changed = True
    while changed:
        changed = False
        for suffix in _LEGAL_SUFFIXES:
            size = len(suffix)
            if len(stripped) > size and tuple(stripped[-size:]) == suffix:
                del stripped[-size:]
                changed = True
                break
    if not stripped or all(token in _LEGAL_TOKENS for token in stripped):
        return " ".join(tokens)
    return " ".join(stripped)


def resolve_alias_file(data_root: Path, default: Path) -> Path:
    """Use an explicit private alias file, a dataset-local one, or the empty default."""
    import os

    override = os.environ.get("PCE_VENDOR_ALIAS_FILE")
    if override:
        return Path(override).expanduser()
    dataset_file = data_root / "vendor_aliases.csv"
    return dataset_file if dataset_file.is_file() else default


def load_aliases(path: Path) -> dict[str, str]:
    """Read a reviewed alias file with the columns: alias,vendor_id."""
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        lines = [
            line
            for line in handle
            if line.strip() and not line.lstrip().startswith("#")
        ]
    aliases: dict[str, str] = {}
    for row in csv.DictReader(lines):
        alias = (row.get("alias") or "").strip()
        vendor_id = (row.get("vendor_id") or "").strip()
        if not alias or not vendor_id:
            msg = f"Alias file {path} has a row without alias or vendor_id"
            raise ValueError(msg)
        aliases[alias] = vendor_id
    return aliases


class VendorMatcher:
    def __init__(
        self,
        vendors: Iterable[Vendor],
        aliases: Mapping[str, str] | None = None,
        *,
        suggest_threshold: float = 80.0,
        ambiguity_margin: float = 2.0,
        max_candidates: int = 3,
    ) -> None:
        self._vendors: dict[str, Vendor] = {}
        for vendor in vendors:
            self._vendors.setdefault(vendor.vendor_id, vendor)
        self._by_key: dict[str, list[str]] = defaultdict(list)
        for vendor in self._vendors.values():
            key = normalize_vendor_name(vendor.canonical_name)
            if key:
                self._by_key[key].append(vendor.vendor_id)
        self._fuzzy_keys = sorted(self._by_key)
        self._aliases = self._build_aliases(aliases or {})
        self.suggest_threshold = suggest_threshold
        self.ambiguity_margin = ambiguity_margin
        self.max_candidates = max_candidates

    def _build_aliases(self, aliases: Mapping[str, str]) -> dict[str, str]:
        built: dict[str, str] = {}
        for alias, vendor_id in aliases.items():
            if vendor_id not in self._vendors:
                msg = f"Alias {alias!r} points to unknown vendor {vendor_id!r}"
                raise ValueError(msg)
            key = normalize_vendor_name(alias)
            if not key:
                msg = f"Alias {alias!r} is empty after normalization"
                raise ValueError(msg)
            if built.get(key, vendor_id) != vendor_id:
                msg = f"Alias {alias!r} maps to more than one vendor"
                raise ValueError(msg)
            built[key] = vendor_id
        return built

    def _candidate(self, vendor_id: str, score: float) -> VendorCandidate:
        vendor = self._vendors[vendor_id]
        return VendorCandidate(vendor_id, vendor.canonical_name, score)

    def _result(
        self,
        raw: str,
        key: str,
        status: MatchStatus,
        source_ref: SourceRef | None,
        *,
        vendor_id: str | None = None,
        score: float | None = None,
        candidates: tuple[VendorCandidate, ...] = (),
        note: str | None = None,
    ) -> VendorMatchResult:
        canonical = self._vendors[vendor_id].canonical_name if vendor_id else None
        return VendorMatchResult(
            raw_name=raw,
            normalized_key=key,
            status=status,
            vendor_id=vendor_id,
            canonical_name=canonical,
            score=score,
            candidates=candidates,
            note=note,
            source_ref=source_ref,
        )

    def match(
        self, raw_name: str | None, source_ref: SourceRef | None = None
    ) -> VendorMatchResult:
        raw = raw_name or ""
        key = normalize_vendor_name(raw)
        if not key:
            return self._result(
                raw, key, MatchStatus.UNMATCHED, source_ref, note="BLANK_NAME"
            )

        exact_ids = self._by_key.get(key, [])
        if len(exact_ids) == 1:
            return self._result(
                raw,
                key,
                MatchStatus.MATCHED_EXACT,
                source_ref,
                vendor_id=exact_ids[0],
                score=100.0,
            )
        if len(exact_ids) > 1:
            return self._result(
                raw,
                key,
                MatchStatus.AMBIGUOUS,
                source_ref,
                score=100.0,
                candidates=tuple(self._candidate(v, 100.0) for v in exact_ids),
                note="DUPLICATE_VENDOR_NAME",
            )

        alias_id = self._aliases.get(key)
        if alias_id:
            return self._result(
                raw,
                key,
                MatchStatus.MATCHED_ALIAS,
                source_ref,
                vendor_id=alias_id,
                score=100.0,
                note="REVIEWED_ALIAS",
            )
        return self._fuzzy(raw, key, source_ref)

    def _fuzzy(
        self, raw: str, key: str, source_ref: SourceRef | None
    ) -> VendorMatchResult:
        hits = process.extract(
            key,
            self._fuzzy_keys,
            scorer=fuzz.token_sort_ratio,
            limit=self.max_candidates + 2,
            score_cutoff=self.suggest_threshold,
        )
        candidates: list[VendorCandidate] = []
        for choice, score, _index in hits:
            for vendor_id in self._by_key[choice]:
                candidates.append(self._candidate(vendor_id, float(score)))
        candidates = sorted(candidates, key=lambda c: (-c.score, c.vendor_id))
        candidates = candidates[: self.max_candidates]
        if not candidates:
            return self._result(raw, key, MatchStatus.UNMATCHED, source_ref)

        top = candidates[0].score
        close = [c for c in candidates if top - c.score <= self.ambiguity_margin]
        status = MatchStatus.AMBIGUOUS if len(close) > 1 else MatchStatus.SUGGESTED
        return self._result(
            raw,
            key,
            status,
            source_ref,
            score=top,
            candidates=tuple(candidates),
            note="FUZZY_SUGGESTION_NEEDS_HUMAN_REVIEW",
        )

    def match_record(self, record: SupplierPriceRecord) -> VendorMatchResult:
        return self.match(record.supplier_name_raw, record.source_ref)


def match_price_records(
    matcher: VendorMatcher, records: Iterable[SupplierPriceRecord]
) -> list[tuple[SupplierPriceRecord, VendorMatchResult]]:
    return [(record, matcher.match_record(record)) for record in records]


def summarize_suppliers(
    pairs: Sequence[tuple[SupplierPriceRecord, VendorMatchResult]],
) -> list[SupplierSummary]:
    """One row per distinct normalized supplier name, in first-seen order."""
    groups: dict[str, list[tuple[SupplierPriceRecord, VendorMatchResult]]] = {}
    for record, result in pairs:
        group_key = result.normalized_key or f"<blank>:{record.supplier_name_raw}"
        groups.setdefault(group_key, []).append((record, result))
    summaries = []
    for group_key, items in groups.items():
        first_result = items[0][1]
        summaries.append(
            SupplierSummary(
                normalized_key=group_key,
                raw_names=tuple(sorted({r.supplier_name_raw for r, _ in items})),
                status=first_result.status,
                vendor_id=first_result.vendor_id,
                candidates=first_result.candidates,
                record_count=len(items),
                first_source_ref=items[0][0].source_ref,
            )
        )
    return summaries


def unconfirmed_suppliers(
    summaries: Iterable[SupplierSummary],
) -> list[SupplierSummary]:
    """Suppliers with no confirmed SAP vendor: new, suggested or ambiguous."""
    return [s for s in summaries if s.status not in CONFIRMED_STATUSES]
