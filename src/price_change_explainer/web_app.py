"""Read-only Flask procurement interface for generated comparison reports."""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
from typing import Any

from flask import Flask, Response, abort, jsonify, render_template, request

from .ai_explainer import explain_product


def _read_json(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return payload if isinstance(payload, list) else []


def _read_quality(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def spreadsheet_text(value: Any) -> Any:
    """Keep untrusted text inert when a CSV is opened in a spreadsheet."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def create_app(data_dir: str | Path | None = None) -> Flask:
    """Create a local read-only app; only generated reports are read."""
    app = Flask(__name__)
    report_dir = Path(data_dir) if data_dir is not None else (
        Path(os.environ.get("PCE_REPORT_DIR", Path.cwd() / ".data"))
    )
    app.config["REPORT_DIR"] = report_dir.resolve()
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024

    @app.after_request
    def add_local_security_headers(response: Response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'",
        )
        return response

    def load_products() -> list[dict[str, Any]]:
        products = _read_json(app.config["REPORT_DIR"] / "product_comparisons.json")
        return sorted(products, key=lambda item: str(item.get("product_id", "")))

    def load_quality() -> list[dict[str, str]]:
        return _read_quality(app.config["REPORT_DIR"] / "data_quality_issues.csv")

    @app.get("/health")
    def health() -> Response:
        return Response("ok\n", mimetype="text/plain")

    @app.get("/")
    def index():
        products = load_products()
        return render_template("index.html", products=products, reports_ready=bool(products))

    @app.get("/products/<product_id>")
    def product_detail(product_id: str):
        product = next((item for item in load_products()
                        if str(item.get("product_id")) == product_id), None)
        if product is None:
            abort(404)
        return render_template("product.html", product=product,
                               components=product.get("components") or [])

    @app.get("/products/<product_id>/components/<component_id>")
    def component_detail(product_id: str, component_id: str):
        product = next((item for item in load_products()
                        if str(item.get("product_id")) == product_id), None)
        if product is None:
            abort(404)
        component = next((item for item in (product.get("components") or [])
                          if str(item.get("component_id")) == component_id), None)
        if component is None:
            abort(404)
        return render_template("component.html", product=product, component=component)

    @app.post("/api/products/<product_id>/explain")
    def explain_product_route(product_id: str):
        origin = request.headers.get("Origin")
        if origin and origin.rstrip("/") != request.host_url.rstrip("/"):
            abort(403)
        product = next((item for item in load_products()
                        if str(item.get("product_id")) == product_id), None)
        if product is None:
            abort(404)
        result = explain_product(
            product,
            log_path=app.config["REPORT_DIR"] / "ai_runs.jsonl",
        )
        return jsonify(result)

    @app.get("/quality")
    def quality():
        issues = load_quality()
        code = request.args.get("code", "").strip()
        severity = request.args.get("severity", "").strip().upper()
        if code:
            issues = [item for item in issues if item.get("code") == code]
        if severity:
            issues = [item for item in issues if item.get("severity", "").upper() == severity]
        codes = sorted({item.get("code", "") for item in load_quality() if item.get("code")})
        return render_template("quality.html", issues=issues, codes=codes,
                               selected_code=code, selected_severity=severity)

    @app.get("/products/<product_id>/report.csv")
    def product_csv(product_id: str):
        product = next((item for item in load_products()
                        if str(item.get("product_id")) == product_id), None)
        if product is None:
            abort(404)
        output = io.StringIO(newline="")
        fields = [
            "product_id", "product_description", "component_id",
            "component_description", "movement", "old_extended_cost_myr",
            "current_extended_cost_myr", "delta_myr", "contribution_percent",
            "old_source_ref", "current_source_ref", "supplier_remarks",
        ]
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for component in product.get("components") or []:
            writer.writerow({
                "product_id": product.get("product_id", ""),
                "product_description": spreadsheet_text(product.get("product_description", "")),
                "component_id": component.get("component_id", ""),
                "component_description": spreadsheet_text(component.get("component_description", "")),
                "movement": component.get("movement", ""),
                "old_extended_cost_myr": component.get("old_extended_cost_myr", ""),
                "current_extended_cost_myr": component.get("current_extended_cost_myr", ""),
                "delta_myr": component.get("delta_myr", ""),
                "contribution_percent": component.get("contribution_percent", ""),
                "old_source_ref": json.dumps(component.get("old_source_ref"), ensure_ascii=False),
                "current_source_ref": json.dumps(component.get("current_source_ref"), ensure_ascii=False),
                "supplier_remarks": json.dumps(component.get("supplier_remarks") or [], ensure_ascii=False),
            })
        return Response(
            output.getvalue(), mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="product-{product_id}-comparison.csv"'},
        )

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("404.html"), 404

    return app
