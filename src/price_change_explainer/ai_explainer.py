"""Evidence-grounded AI explanations for deterministic procurement comparisons.

Uses an OpenAI-compatible Chat Completions endpoint via the Python standard
library. API credentials are read from environment variables and are never
returned in responses or written to logs.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PROMPT_VERSION = "1.1.0"

SYSTEM_PROMPT = """Prioritize the supplier-reported themes for each component.
The input contains local component references and approved theme codes only.
Return a JSON object with a "key_drivers" array. Each entry has "component_id"
and "themes". Include each component once. In "themes", rank every supplied
theme for that component once. Return codes only. Never infer a cause.
The application renders the comparison, original wording and citations locally.
"""

THEME_LABELS = {
    "raw_material": "Raw materials",
    "labour": "Labour",
    "freight": "Freight",
    "currency": "Currency",
    "tax_duty": "Tax and duty",
    "commercial": "Commercial terms",
}
MAX_RESPONSE_BYTES = 256_000


@dataclass(frozen=True)
class ModelConfig:
    name: str
    base_url: str
    model: str
    api_key: str
    timeout_seconds: int = 45
    input_cost_per_million: Decimal | None = None
    output_cost_per_million: Decimal | None = None


class AIConfigurationError(ValueError):
    pass


class AIRequestError(RuntimeError):
    pass


def _decimal_env(name: str) -> Decimal | None:
    value = os.getenv(name, "").strip()
    if not value:
        return None
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise AIConfigurationError(f"{name} must be a decimal number") from exc
    if not result.is_finite() or result < 0:
        raise AIConfigurationError(f"{name} cannot be negative")
    return result


def load_model_config(slot: str = "primary") -> ModelConfig:
    """Load primary or secondary model configuration without exposing the key."""
    if os.getenv("PCE_AI_DISABLED") == "1":
        raise AIConfigurationError("AI is disabled for this session")
    normalized = slot.strip().lower()
    if normalized not in {"primary", "secondary"}:
        raise AIConfigurationError("slot must be 'primary' or 'secondary'")
    # Source developers may use a local ignored .env file; installed users use
    # the per-user settings JSON. Existing process environment values win.
    from .settings import apply_settings_to_environment, load_dotenv_file, load_settings
    load_dotenv_file()
    try:
        saved_settings = load_settings()
    except (TypeError, ValueError):
        saved_settings = None
    if saved_settings:
        apply_settings_to_environment(saved_settings)
    prefix = f"PCE_AI_{normalized.upper()}"
    base_url = os.getenv(f"{prefix}_BASE_URL", "").strip()
    model = os.getenv(f"{prefix}_MODEL", "").strip()
    api_key = os.getenv("PCE_AI_API_KEY", "").strip()
    if not base_url or not model or not api_key:
        raise AIConfigurationError(
            f"Configure {prefix}_BASE_URL, {prefix}_MODEL and PCE_AI_API_KEY"
        )
    if not valid_provider_url(base_url):
        raise AIConfigurationError("AI base URL must use HTTPS (or localhost for testing)")
    return ModelConfig(
        name=normalized,
        base_url=base_url.rstrip("/"),
        model=model,
        api_key=api_key,
        timeout_seconds=max(1, min(60, int(os.getenv("PCE_AI_TIMEOUT_SECONDS", "45")))),
        input_cost_per_million=_decimal_env(f"{prefix}_INPUT_USD_PER_MILLION"),
        output_cost_per_million=_decimal_env(f"{prefix}_OUTPUT_USD_PER_MILLION"),
    )


def _source_ref(ref: Any) -> dict[str, Any] | None:
    if ref is None:
        return None
    if isinstance(ref, dict):
        return {
            key: ref.get(key)
            for key in ("file_path", "file", "sheet", "row", "field", "original_value")
            if ref.get(key) is not None
        }
    return None


def valid_provider_url(value: str) -> bool:
    try:
        url = urlsplit(value)
        return bool(
            url.hostname and not url.username and url.password is None
            and not url.query and not url.fragment
            and (url.scheme == "https" or (url.scheme == "http" and url.hostname == "127.0.0.1"))
            and not any(char.isspace() or char == chr(92) for char in value)
        )
    except ValueError:
        return False


class _NoProviderRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_provider(request: urllib.request.Request, *, timeout: int):
    """Keep credentials and data on the endpoint the user configured."""
    return urllib.request.build_opener(_NoProviderRedirect()).open(request, timeout=timeout)


def _specific_remarks(component: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item for item in component.get("supplier_remarks", []) or []
        if item.get("reason_status") == "SPECIFIC" and item.get("original_reason")
    ]


def build_explanation_input(product: dict[str, Any]) -> dict[str, Any]:
    """Send only controlled theme codes and request-local component references."""
    components = []
    for index, component in enumerate(product.get("components") or []):
        if _as_decimal(component.get("delta_myr")) == 0:
            continue
        themes = sorted({
            item["reason_theme"] for item in _specific_remarks(component)
            if item.get("reason_theme") in THEME_LABELS
        })
        components.append({"component_id": str(index + 1), "themes": themes})
    return {"components": components}


def _render_driver(component: dict[str, Any], themes: list[str]) -> str:
    heading = (
        f"Observed component cost {str(component.get('movement', 'changed')).lower()} "
        f"(MYR {component.get('delta_myr', '')})."
    )
    specific = _specific_remarks(component)
    if not specific:
        return f"{heading} No confirmed specific supplier reason is established in the available 2026 records."
    theme_text = f" Reported themes: {', '.join(THEME_LABELS[theme] for theme in themes)}." if themes else ""
    phrases = " ".join(
        f"{item.get('supplier_name') or 'Supplier'}: “{item['original_reason']}”"
        for item in specific
    )
    return (
        f"{heading}{theme_text} Supplier-stated wording: {phrases} "
        "The records do not establish which remark, if any, explains the SAP movement."
    )


def deterministic_fallback(product: dict[str, Any]) -> dict[str, Any]:
    """Produce a safe explanation without calling a model."""
    delta = str(product.get("delta_myr", "not available"))
    movement = "increased" if _as_decimal(delta) > 0 else (
        "decreased" if _as_decimal(delta) < 0 else "did not change"
    )
    drivers = []
    for component in product.get("components", []) or []:
        if _as_decimal(component.get("delta_myr")) == 0:
            continue
        specific = _specific_remarks(component)
        drivers.append({
            "component_id": str(component.get("component_id", "")),
            "movement": component.get("movement", "UNKNOWN"),
            "delta_myr": str(component.get("delta_myr", "")),
            "explanation": _render_driver(component, []),
            "evidence_refs": _component_evidence_refs(component),
            "supplier_stated_reasons": [
                {
                    "supplier": item.get("supplier_name"),
                    "wording": item.get("original_reason"),
                    "source_ref": _source_ref(item.get("source_ref")),
                    "qualification": "Supplier-stated wording; not independently verified.",
                }
                for item in specific
            ],
            "reason_status": (
                "SPECIFIC_SUPPLIER_WORDING_AVAILABLE"
                if specific else "NO_CONFIRMED_SPECIFIC_REASON"
            ),
        })
    return {
        "status": "DETERMINISTIC_FALLBACK",
        "product_id": str(product.get("product_id", "")),
        "summary": (
            f"Product {product.get('product_id', '')} material cost {movement} "
            f"by MYR {delta}. This is the deterministic comparison result."
        ),
        "cost_change_myr": delta,
        "key_drivers": drivers,
        "limitations": [
            "This explanation was generated without an AI model.",
            "Supplier remarks are not independent proof of the cause.",
            "No specific cause is asserted where the source reason is blank, vague, pending, unverified, unclassified or contradictory.",
            "SAP cost values remain authoritative.",
        ],
        "evidence_refs": [
            _source_ref(product.get("old_source_ref")),
            *[_source_ref(ref) for ref in product.get("current_source_refs", [])],
        ],
    }


def _as_decimal(value: Any) -> Decimal:
    try:
        result = Decimal(str(value or "0"))
        return result if result.is_finite() else Decimal(0)
    except (InvalidOperation, ValueError):
        return Decimal(0)


def _response_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "required": [
            "product_id", "summary", "cost_change_myr",
            "key_drivers", "limitations", "evidence_refs",
        ],
        "properties": {
            "product_id": {"type": "string"},
            "summary": {"type": "string"},
            "cost_change_myr": {"type": "string"},
            "key_drivers": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": [
                        "component_id", "movement", "delta_myr",
                        "explanation", "supplier_reason_status", "evidence_refs",
                    ],
                    "properties": {
                        "component_id": {"type": "string"},
                        "movement": {"type": "string"},
                        "delta_myr": {"type": "string"},
                        "explanation": {"type": "string"},
                        "supplier_reason_status": {"type": "string"},
                        "evidence_refs": {"type": "array", "items": {"type": "object"}},
                    },
                    "additionalProperties": False,
                },
            },
            "limitations": {"type": "array", "items": {"type": "string"}},
            "evidence_refs": {"type": "array", "items": {"type": "object"}},
        },
        "additionalProperties": False,
    }


def _component_evidence_refs(component: dict[str, Any]) -> list[dict[str, Any]]:
    """Build a de-duplicated component evidence list from trusted input records."""
    refs: list[dict[str, Any]] = []
    seen: set[str] = set()
    candidates = [
        component.get("old_source_ref"),
        component.get("current_source_ref"),
        *[
            item.get("source_ref")
            for item in (component.get("supplier_remarks", []) or [])
        ],
    ]
    for ref in candidates:
        normalized = _source_ref(ref)
        if normalized is None:
            continue
        key = json.dumps(normalized, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            refs.append(normalized)
    return refs


def validate_model_explanation(
    payload: Any, product: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Accept rankings only when they exactly cover the approved themes."""
    if not isinstance(payload, dict) or set(payload) != {"key_drivers"}:
        raise ValueError("AI response must contain only key_drivers")
    if not isinstance(payload["key_drivers"], list):
        raise TypeError("AI key_drivers must be an array")

    allowed = {
        row["component_id"]: row["themes"]
        for row in build_explanation_input(product)["components"]
    }
    rankings: dict[str, list[str]] = {}
    for row in payload["key_drivers"]:
        if not isinstance(row, dict) or set(row) != {"component_id", "themes"}:
            raise ValueError("Invalid theme ranking fields")
        reference = row["component_id"]
        themes = row["themes"]
        if not isinstance(reference, str) or reference not in allowed or reference in rankings:
            raise ValueError("Unknown or repeated component reference")
        if not isinstance(themes, list) or not all(isinstance(theme, str) for theme in themes):
            raise TypeError("Theme rankings must be lists of codes")
        if sorted(themes) != allowed[reference]:
            raise ValueError("Theme ranking must contain exactly the supplied codes")
        rankings[reference] = themes
    if rankings.keys() != allowed.keys():
        raise ValueError("Theme ranking omitted one or more components")

    result = deterministic_fallback(product)
    result["status"] = "AI"
    result["limitations"] = result["limitations"][1:]
    driver_rows = iter(result["key_drivers"])
    for index, component in enumerate(product.get("components") or []):
        reference = str(index + 1)
        if reference in rankings:
            driver = next(driver_rows)
            driver["explanation"] = _render_driver(component, rankings[reference])
            driver["supplier_reason_status"] = driver["reason_status"]
    return result, {"key_drivers": payload["key_drivers"]}


def validate_explanation(payload: Any, product: dict[str, Any]) -> dict[str, Any]:
    """Validate shape and enforce deterministic product ID/cost figures."""
    if not isinstance(payload, dict):
        raise TypeError("AI response must be a JSON object")
    required = _response_schema()["required"]
    missing = sorted(set(required) - set(payload))
    if missing:
        raise ValueError(f"AI response is missing required fields: {missing}")
    if set(payload) - set(_response_schema()["properties"]):
        raise ValueError("AI response contains unexpected top-level fields")
    if not isinstance(payload["summary"], str) or not isinstance(payload["key_drivers"], list):
        raise TypeError("AI response has invalid field types")
    if not isinstance(payload["limitations"], list) or not isinstance(payload["evidence_refs"], list):
        raise TypeError("AI response has invalid evidence or limitation fields")
    expected_id = str(product.get("product_id", ""))
    expected_delta = str(product.get("delta_myr", ""))
    if str(payload["product_id"]) != expected_id:
        raise ValueError("AI response changed the product identifier")
    # The model cannot alter deterministic financial results.
    payload["cost_change_myr"] = expected_delta
    components = {
        str(item.get("component_id")): item
        for item in product.get("components", []) or []
    }
    allowed_ref_keys = set()

    def add_ref(ref: Any) -> None:
        if isinstance(ref, dict):
            allowed_ref_keys.add(json.dumps(ref, sort_keys=True, ensure_ascii=False))

    add_ref(_source_ref(product.get("old_source_ref")))
    for ref in product.get("current_source_refs", []) or []:
        add_ref(_source_ref(ref))
    for component in components.values():
        add_ref(_source_ref(component.get("old_source_ref")))
        add_ref(_source_ref(component.get("current_source_ref")))
        for remark in component.get("supplier_remarks", []) or []:
            add_ref(_source_ref(remark.get("source_ref")))

    def check_refs(refs: Any, allowed: set[str] | None = None) -> None:
        if not isinstance(refs, list):
            raise TypeError("evidence_refs must be an array")
        valid = allowed if allowed is not None else allowed_ref_keys
        for ref in refs:
            if not isinstance(ref, dict):
                raise TypeError("Each evidence reference must be an object")
            if json.dumps(ref, sort_keys=True, ensure_ascii=False) not in valid:
                raise ValueError("AI response cites a source reference not present in the input")

    check_refs(payload["evidence_refs"])
    seen_components = set()
    changed_components = {
        component_id for component_id, component in components.items()
        if _as_decimal(component.get("delta_myr")) != 0
    }
    for driver in payload["key_drivers"]:
        if not isinstance(driver, dict):
            raise TypeError("Each key driver must be an object")
        component_id = str(driver.get("component_id", ""))
        if component_id not in components:
            raise ValueError("AI response references an unknown component")
        if component_id in seen_components:
            raise ValueError("AI response repeats a component")
        seen_components.add(component_id)
        if set(driver) - {
            "component_id", "movement", "delta_myr", "explanation",
            "supplier_reason_status", "evidence_refs",
        }:
            raise ValueError("AI driver contains unexpected fields")
        if not isinstance(driver.get("explanation"), str):
            raise TypeError("AI driver explanation must be text")
        source_component = components[component_id]
        component_refs: set[str] = set()
        component_ref_objects: list[dict[str, Any]] = []
        for ref in (
            source_component.get("old_source_ref"),
            source_component.get("current_source_ref"),
            *[item.get("source_ref") for item in (source_component.get("supplier_remarks", []) or [])],
        ):
            normalized = _source_ref(ref)
            if normalized:
                key = json.dumps(normalized, sort_keys=True, ensure_ascii=False)
                component_refs.add(key)
                if key not in {json.dumps(item, sort_keys=True, ensure_ascii=False) for item in component_ref_objects}:
                    component_ref_objects.append(normalized)
        check_refs(driver.get("evidence_refs"), component_refs)
        driver["movement"] = str(source_component.get("movement", "UNKNOWN"))
        driver["delta_myr"] = str(source_component.get("delta_myr", ""))
        remarks = source_component.get("supplier_remarks", []) or []
        specific = [
            item for item in remarks
            if item.get("reason_status") == "SPECIFIC" and item.get("original_reason")
        ]
        driver["supplier_reason_status"] = (
            "SPECIFIC_SUPPLIER_WORDING_AVAILABLE" if specific
            else "NO_CONFIRMED_SPECIFIC_REASON" if remarks
            else "NO_2026_SUPPLIER_REMARK"
        )
        driver["explanation"] = _render_driver(source_component, [])
        # Evidence links are rebuilt from this component's own source records so a
        # model cannot omit or cross-attribute the source of a reason.
        driver["evidence_refs"] = component_ref_objects
    if seen_components != changed_components:
        raise ValueError("AI response omitted one or more changed components")
    # Cost and product totals are deterministic facts, never model-generated.
    delta = _as_decimal(product.get("delta_myr"))
    direction = "increased" if delta > 0 else "decreased" if delta < 0 else "did not change"
    payload["summary"] = (
        f"{product.get('product_description', 'Product')} ({expected_id}) material cost "
        f"{direction} from MYR {product.get('old_material_cost_myr', 'not available')} "
        f"to MYR {product.get('current_material_cost_myr', 'not available')}; "
        f"the net movement is MYR {product.get('delta_myr', '')}. Supplier remarks below "
        "are supporting evidence, not independently verified proof of causation."
    )
    payload["limitations"] = deterministic_fallback(product)["limitations"][1:]
    payload["evidence_refs"] = [
        _source_ref(product.get("old_source_ref")),
        *[_source_ref(ref) for ref in product.get("current_source_refs", [])],
    ]
    payload["evidence_refs"] = [ref for ref in payload["evidence_refs"] if ref]
    return payload


def _extract_json_content(response: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(response, dict):
        raise AIRequestError("Model response must be an object")
    choices = response.get("choices") or []
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise AIRequestError("Model response contained no choices")
    message = choices[0].get("message")
    if not isinstance(message, dict):
        raise AIRequestError("Model response contained no message")
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str):
        raise AIRequestError("Model response did not contain text JSON")
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        raise AIRequestError("Model response was not valid JSON") from exc
    usage = response.get("usage")
    return parsed, usage if isinstance(usage, dict) else {}


def _usage_count(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


def _log_event(event: dict[str, Any], log_path: Path) -> None:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
    except OSError:
        return


def explain_product(
    product: dict[str, Any],
    *,
    config: ModelConfig | None = None,
    log_path: str | Path = ".data/ai_runs.jsonl",
) -> dict[str, Any]:
    """Call the configured model; safely fall back if config/API/validation fails."""
    started = time.monotonic()
    if config is None:
        try:
            config = load_model_config("primary")
        except (AIConfigurationError, ValueError) as exc:
            result = deterministic_fallback(product)
            _log_event({
                "timestamp": datetime.now(UTC).isoformat(),
                "model_slot": "primary",
                "model": None,
                "prompt_version": PROMPT_VERSION,
                "status": "FALLBACK_CONFIGURATION",
                "error_type": type(exc).__name__,
                "latency_ms": round((time.monotonic() - started) * 1000),
                "estimated_cost_usd": "0",
            }, Path(log_path))
            return result

    user_payload = build_explanation_input(product)
    request_body = {
        "model": config.model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(user_payload)},
        ],
        "response_format": {"type": "json_object"},
    }
    status = "SUCCESS"
    error_type = None
    usage: dict[str, Any] = {}
    checked_output = None
    try:
        if not valid_provider_url(config.base_url):
            raise AIConfigurationError("Invalid provider URL")
        endpoint = config.base_url.rstrip("/")
        if not endpoint.endswith("/chat/completions"):
            endpoint += "/chat/completions"
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(request_body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {config.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with open_provider(request, timeout=config.timeout_seconds) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise AIRequestError("Model response exceeded the size limit")
        payload, usage = _extract_json_content(json.loads(raw))
        result, checked_output = validate_model_explanation(payload, product)
    except (OSError, ValueError, TypeError, AIRequestError) as exc:
        status = "FALLBACK_ERROR"
        error_type = type(exc).__name__
        result = deterministic_fallback(product)

    prompt_tokens = _usage_count(usage.get("prompt_tokens"))
    completion_tokens = _usage_count(usage.get("completion_tokens"))
    cost = None
    if config.input_cost_per_million is not None and config.output_cost_per_million is not None:
        cost = (
            Decimal(prompt_tokens) * config.input_cost_per_million
            + Decimal(completion_tokens) * config.output_cost_per_million
        ) / Decimal(1_000_000)
    _log_event({
        "timestamp": datetime.now(UTC).isoformat(),
        "prompt_version": PROMPT_VERSION,
        "model_slot": config.name,
        "model": config.model,
        "status": status,
        "error_type": error_type,
        "latency_ms": round((time.monotonic() - started) * 1000),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_cost_usd": str(cost) if cost is not None else None,
        "cost_estimate_status": "PRICING_CONFIGURED" if cost is not None else "PRICE_NOT_CONFIGURED",
        "input": user_payload,
        "output": checked_output,
    }, Path(log_path))
    return result


def compare_models(
    product: dict[str, Any],
    *,
    log_path: str | Path = ".data/ai_runs.jsonl",
) -> dict[str, Any]:
    """Run the same comparison through both configured model slots."""
    results: dict[str, Any] = {}
    for slot in ("primary", "secondary"):
        try:
            config = load_model_config(slot)
            results[slot] = explain_product(
                product, config=config, log_path=log_path
            )
        except AIConfigurationError as exc:
            _log_event({
                "timestamp": datetime.now(UTC).isoformat(),
                "model_slot": slot,
                "model": None,
                "status": "NOT_CONFIGURED",
                "error_type": type(exc).__name__,
                "estimated_cost_usd": "0",
            }, Path(log_path))
            results[slot] = {
                "status": "NOT_CONFIGURED",
                "message": str(exc),
            }
    return results
