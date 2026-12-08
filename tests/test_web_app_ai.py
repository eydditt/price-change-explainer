import csv
import json

from price_change_explainer import web_app
from price_change_explainer.web_app import create_app


def write_reports(root):
    product = {
        "product_id": "200001",
        "product_description": "Test product",
        "old_material_cost_myr": "58.0214",
        "current_material_cost_myr": "61.6005",
        "delta_myr": "3.5791",
        "change_percent": "6.168",
        "components": [{
            "component_id": "100018",
            "component_description": "Basket",
            "item_number": "0010",
            "old_extended_cost_myr": "9.6545",
            "current_extended_cost_myr": "10.9112",
            "delta_myr": "1.2567",
            "contribution_percent": "35.1",
            "movement": "INCREASE",
            "old_source_ref": {"file_path": "OldBOM.xlsx", "sheet": "Costing FY2025", "row": 30},
            "current_source_ref": {"file_path": "SAP_EXPORT_COSTED_BOM.csv", "row": 14},
            "supplier_remarks": [{
                "supplier_name": "Example Plastics",
                "vendor_id": "100011",
                "match_status": "MATCHED_ALIAS",
                "effective_date": "2026-09-01",
                "currency": "USD",
                "price": "2.64",
                "price_per": None,
                "original_reason": "Aluminium price increase",
                "reason_status": "SPECIFIC",
                "reason_code": None,
                "reason_display": "Aluminium price increase",
                "source_ref": {"file_path": "PriceList.xlsx", "sheet": "PRICE LIST", "row": 22},
            }],
            "warnings": [],
        }],
        "warnings": [],
        "old_source_ref": {"file_path": "OldBOM.xlsx", "row": 2},
        "current_source_refs": [{"file_path": "SAP_EXPORT_COSTED_BOM.csv", "row": 14}],
    }
    (root / "product_comparisons.json").write_text(json.dumps([product]), encoding="utf-8")
    with (root / "data_quality_issues.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["code", "severity", "message", "related_record_ids", "source_refs"])
        writer.writeheader()
        writer.writerow({"code": "VAGUE_REASON", "severity": "HIGH", "message": "No reason recorded", "related_record_ids": '["100018"]', "source_refs": "PriceList.xlsx row 22"})


def test_ai_explanation_route_uses_fallback_and_logs(tmp_path, monkeypatch):
    write_reports(tmp_path)
    monkeypatch.setattr(
        web_app, "explain_product",
        lambda product, log_path: {
            "status": "DETERMINISTIC_FALLBACK",
            "product_id": product["product_id"],
        },
    )
    response = create_app(tmp_path).test_client().post("/api/products/200001/explain")
    assert response.status_code == 200
    assert response.json["status"] == "DETERMINISTIC_FALLBACK"
    assert response.json["product_id"] == "200001"


def test_ai_explanation_route_unknown_product_is_404(tmp_path):
    write_reports(tmp_path)
    assert create_app(tmp_path).test_client().post("/api/products/999999/explain").status_code == 404


def test_explanation_route_rejects_cross_origin_request(tmp_path):
    write_reports(tmp_path)
    response = create_app(tmp_path).test_client().post(
        "/api/products/200001/explain",
        headers={"Origin": "https://attacker.example"},
    )
    assert response.status_code == 403
