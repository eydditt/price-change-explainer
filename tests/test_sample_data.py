import json
from pathlib import Path

from price_change_explainer.ai_explainer import build_explanation_input, validate_model_explanation
from scripts.evaluate_ai_models import score_result
from scripts.run_pipeline import main as run_pipeline


def test_fictional_sample_pipeline_builds_three_product_reports(tmp_path, monkeypatch):
    monkeypatch.setenv("CAPSTONE1_DATA_ROOT", "sample_data")
    monkeypatch.setenv("PCE_REPORT_DIR", str(tmp_path))
    assert run_pipeline() == 0
    products = json.loads((tmp_path / "product_comparisons.json").read_text(encoding="utf-8"))
    assert len(products) == 3
    by_id = {item["product_id"]: item for item in products}
    assert by_id["200001"]["delta_myr"] == "3.0000"
    assert by_id["200002"]["delta_myr"] == "-1.0000"
    assert by_id["200003"]["delta_myr"] == "3.0000"
    summary = json.loads((tmp_path / "data_quality_summary.json").read_text(encoding="utf-8"))
    assert summary["source_inventory"]["excel_price_records"] == 15
    assert summary["issue_counts"]["REASON_UNCLASSIFIED"] == 1


    cases = json.loads(Path("submission/unseen_questions.json").read_text(encoding="utf-8"))
    assert len(cases) == 5
    for case in cases:
        product = by_id[case["product_id"]]
        model_fixture = {"key_drivers": build_explanation_input(product)["components"]}
        result, _ = validate_model_explanation(model_fixture, product)
        assert score_result(result, case["expected"])["all_passed"], case["id"]
