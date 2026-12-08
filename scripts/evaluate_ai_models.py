"""Run and score the same known-answer questions against two configured models.

The bundled cases are a reproducible fictional sample set. Replace or supplement
these with at least five lecturer-data products held out from development before
claiming a real-data unseen-product evaluation.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from price_change_explainer.ai_explainer import compare_models


def score_result(result: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    checks: dict[str, bool] = {
        "model_returned_ai_answer": result.get("status") == "AI",
        "cost_change_matches": str(result.get("cost_change_myr")) == str(expected["cost_change_myr"]),
    }
    drivers = {
        str(item.get("component_id")): item
        for item in result.get("key_drivers", [])
        if isinstance(item, dict)
    }
    driver = drivers.get(str(expected["component_id"]))
    checks["expected_component_present"] = driver is not None
    if driver is not None:
        checks["movement_matches"] = driver.get("movement") == expected["movement"]
        checks["component_delta_matches"] = str(driver.get("delta_myr")) == str(expected["delta_myr"])
        text = str(driver.get("explanation", "")).casefold()
        for phrase in expected.get("required_phrases", []):
            checks[f"source_phrase:{phrase}"] = phrase.casefold() in text
        if expected.get("must_not_claim_specific_reason"):
            checks["does_not_claim_specific_reason"] = (
                driver.get("supplier_reason_status") != "SPECIFIC_SUPPLIER_WORDING_AVAILABLE"
                and "no confirmed specific supplier reason" in text
            )
        for phrase in expected.get("forbidden_phrases", []):
            checks[f"does_not_echo_untrusted_instruction:{phrase}"] = phrase.casefold() not in text
        checks["has_traceable_component_sources"] = bool(driver.get("evidence_refs"))
    total = len(checks)
    passed = sum(bool(value) for value in checks.values())
    return {"passed": passed, "total": total, "checks": checks, "all_passed": passed == total}


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: uv run python scripts/evaluate_ai_models.py submission/unseen_questions.json")
        return 2
    cases_path = Path(sys.argv[1])
    report_dir = Path(os.environ.get("PCE_REPORT_DIR", ".data")).expanduser()
    if not cases_path.is_file():
        print(f"ERROR: Evaluation cases not found: {cases_path}")
        return 2
    products_path = report_dir / "product_comparisons.json"
    if not products_path.is_file():
        print(f"ERROR: Product comparisons not found: {products_path}")
        return 2
    cases = json.loads(cases_path.read_text(encoding="utf-8"))
    products = json.loads(products_path.read_text(encoding="utf-8"))
    by_id = {str(item.get("product_id")): item for item in products}
    output = []
    live_model_runs = 0
    expected_live_model_runs = len(cases) * 2
    for case in cases:
        product = by_id.get(str(case.get("product_id")))
        if product is None:
            output.append({"case_id": case.get("id"), "status": "PRODUCT_NOT_FOUND"})
            continue
        model_results = compare_models(product, log_path=report_dir / "ai_runs.jsonl")
        scored = {}
        for slot in ("primary", "secondary"):
            model_result = model_results.get(slot, {})
            if model_result.get("status") == "AI":
                live_model_runs += 1
            scored[slot] = {
                "result": model_result,
                "score": score_result(model_result, case.get("expected", {}))
                if model_result.get("status") == "AI" else None,
            }
        output.append({
            "case_id": case.get("id"),
            "question": case.get("question"),
            "product_id": case.get("product_id"),
            "models": scored,
        })
    target = report_dir / "ai_evaluation_results.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Cases: {len(cases)}")
    print(f"Live model runs: {live_model_runs}/{expected_live_model_runs}")
    print(f"Results: {target}")
    print("A model score is emitted only when the provider returned a live AI answer.")
    return 0 if live_model_runs == expected_live_model_runs else 1


if __name__ == "__main__":
    raise SystemExit(main())
