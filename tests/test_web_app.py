import csv
import json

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
                "effective_date": "2026-09-01",
                "currency": "USD",
                "price": "2.64",
                "price_per": None,
                "original_reason": "Aluminium price increase",
                "reason_status": "SPECIFIC",
                "reason_display": "Aluminium price increase",
                "source_ref": {"file_path": "PriceList.xlsx", "sheet": "PRICE LIST", "row": 22},
            }],
            "warnings": [],
        }],
        "warnings": [],
    }
    (root / "product_comparisons.json").write_text(json.dumps([product]), encoding="utf-8")
    with (root / "data_quality_issues.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["code", "severity", "message", "related_record_ids", "source_refs"])
        writer.writeheader()
        writer.writerow({"code": "VAGUE_REASON", "severity": "HIGH", "message": "No reason recorded", "related_record_ids": '["100018"]', "source_refs": "PriceList.xlsx row 22"})


def test_home_lists_products(tmp_path):
    write_reports(tmp_path)
    response = create_app(tmp_path).test_client().get("/")
    assert response.status_code == 200
    assert b"200001" in response.data


def test_product_page_shows_costs_and_component(tmp_path):
    write_reports(tmp_path)
    response = create_app(tmp_path).test_client().get("/products/200001")
    assert response.status_code == 200
    assert b"58.0214" in response.data
    assert b"100018" in response.data


def test_component_page_shows_source_and_supplier_reason(tmp_path):
    write_reports(tmp_path)
    response = create_app(tmp_path).test_client().get("/products/200001/components/100018")
    assert response.status_code == 200
    assert b"Aluminium price increase" in response.data
    assert b"OldBOM.xlsx" in response.data
    assert b"row 22" in response.data


def test_quality_page_filters_issue_code(tmp_path):
    write_reports(tmp_path)
    response = create_app(tmp_path).test_client().get("/quality?code=VAGUE_REASON")
    assert response.status_code == 200
    assert b"No reason recorded" in response.data


def test_csv_export_contains_component_and_evidence(tmp_path):
    write_reports(tmp_path)
    response = create_app(tmp_path).test_client().get("/products/200001/report.csv")
    assert response.status_code == 200
    assert b"100018" in response.data
    assert b"OldBOM.xlsx" in response.data


def test_unknown_product_returns_404(tmp_path):
    write_reports(tmp_path)
    assert create_app(tmp_path).test_client().get("/products/999999").status_code == 404


def test_health_endpoint(tmp_path):
    response = create_app(tmp_path).test_client().get("/health")
    assert response.status_code == 200
    assert response.data == b"ok\n"


def test_local_security_headers_are_present(tmp_path):
    response = create_app(tmp_path).test_client().get("/health")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"
