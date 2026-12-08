"""Run one AI explanation against a generated product comparison JSON.

CMD:
  set PCE_AI_API_KEY=...
  set PCE_AI_PRIMARY_BASE_URL=https://your-trainer-endpoint/v1
  set PCE_AI_PRIMARY_MODEL=the-exact-model-id-from-your-trainer
  uv run python scripts\ai_smoke_test.py 200001
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from price_change_explainer.ai_explainer import explain_product


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: uv run python scripts\\ai_smoke_test.py PRODUCT_ID")
        return 2
    report_dir = Path(os.environ.get("PCE_REPORT_DIR", ".data")).expanduser()
    report = report_dir / "product_comparisons.json"
    if not report.is_file():
        print("ERROR: Generate product_comparisons.json in PCE_REPORT_DIR first.")
        return 2
    products = json.loads(report.read_text(encoding="utf-8"))
    product = next(
        (item for item in products if str(item.get("product_id")) == sys.argv[1]),
        None,
    )
    if product is None:
        print(f"ERROR: Product {sys.argv[1]} is not in the comparison report.")
        return 2
    result = explain_product(product, log_path=report_dir / "ai_runs.jsonl")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"\nRun log: {report_dir / 'ai_runs.jsonl'}")
    if result.get("status") != "AI":
        print("WARNING: no live AI answer was returned; the deterministic fallback was used.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
