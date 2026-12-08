# Architecture and data flow --- Price Change Explainer (Scenario 1)

## 1. System boundary

Price Change Explainer is a read-only integration built beside the
mock legacy SAP system.

It does not: - Connect to the legacy SQL Server database. - Call private
legacy-system APIs. - Write to SAP. - Modify SAP exports or company
workbooks.

Its only business inputs are exported files and the existing Excel price
lists and Old Product BOM workbooks.

## 2. Source inventory and authority

  -------------------------------------------------------------------------------------------
  Source                                      Authority / use         Consumer
  ------------------------------------------- ----------------------- -----------------------
  `exports/SE16_MARA.txt`                     SAP material master and `sap_parsers.py`,
                                              base units              data-quality checks

  `exports/SE16_LFA1.txt`                     SAP vendor master       `sap_parsers.py`,
                                                                      supplier matching

  `exports/SE16_TCURR.txt`                    Dated FX rates          `sap_parsers.py`,
                                                                      data-quality checks

  `exports/SAP_EXPORT_BOM.csv`                Current                 `sap_parsers.py`
                                              product/component
                                              structure

  `exports/SAP_EXPORT_COSTED_BOM.csv`         Authoritative FY2026    `sap_parsers.py`,
                                              component and product   comparison engine
                                              material costs

  `exports/SAP_EXPORT_PRICE_CONDITIONS.csv`   SAP supplier price      `sap_parsers.py`,
                                              conditions              quality checks

  `company_files/Old Product Bom/*.xlsx`      FY2025 product BOM      `excel_parsers.py`,
                                              quantities and costs    comparison engine

  `company_files/price_lists/*.xlsx`          Supplier price history  `excel_parsers.py`,
                                              and original remarks    matching, reason
                                                                      classification

  `config/vendor_aliases.csv`                 Reviewed supplier       `vendor_matching.py`
                                              aliases
  -------------------------------------------------------------------------------------------

SAP current costed-BOM values remain authoritative when an Excel
supplier offer differs. The discrepancy is retained as a warning rather
than silently overwriting either source.

## 3. Processing flow

1.  `launcher.py` collects the data-folder selection and AI settings.
2.  `sap_parsers.py` reads SAP text/CSV exports.
3.  `excel_parsers.py` reads supplier price lists and FY2025 Old Product
    BOM workbooks.
4.  `vendor_matching.py` resolves exact supplier names and reviewed
    aliases. Uncertain suppliers remain unmatched.
5.  `comparison_engine.py` joins old and current BOM lines and
    calculates cost movements using `Decimal`.
6.  `reason_classifier.py` classifies original supplier remarks without
    changing their wording.
7.  `data_quality.py` and `scripts/data_quality_report.py` generate
    findings with source references.
8.  `scripts/comparison_report.py` and related scripts write comparison
    JSON/CSV and quality JSON/CSV reports.
9.  `web_app.py` serves product, component and quality pages from a
    local Flask server bound to `127.0.0.1`.
10. An explanation request sends request-local component references and approved theme codes over HTTPS. Raw supplier wording, company identifiers, prices and source references stay local.
11. The response is validated against supplied evidence. Deterministic
    financial values and source references remain authoritative; a safe
    deterministic fallback is available if the AI is unavailable or
    unsupported.

## 4. Data-flow diagram

The existing diagram is `docs/architecture.png`. It should remain in the
repository and be embedded in the README or linked from the architecture
section.

``` text
SAP export files                 Company Excel files
(exports/*.csv, *.txt)            (Old Product Bom/*.xlsx,
        |                          price_lists/*.xlsx)
        |                                  |
        +----------------+-----------------+
                         |
                  Read-only parsers
             (SAP + Excel, source refs)
                         |
              Supplier/vendor matching
                 (exact + aliases)
                         |
             Deterministic comparison
             (Python Decimal; SAP cost)
                         |
              Data-quality classification
             (blank/vague/pending/conflict)
                         |
             JSON / CSV report generation
                         |
                 Local Flask UI
               127.0.0.1:<port>
                         |
               Product/component review
                         |
                Explanation request
                         |
              AI ranks approved theme codes
                 (HTTPS, local key)
                         |
              Response validation
                         |
             Explanation + source evidence
```

The legacy database is outside the flow. No SQL connection is present or
permitted.

## 5. Installed application layout

``` text
Windows Start Menu / Desktop shortcut
  -> PriceChangeExplainer.exe (bundled Python runtime and dependencies)
     -> first-run setup
        -> %APPDATA%\PriceChangeExplainer\settings.json
           (provider key, endpoint, model, selected data folder)
     -> selected read-only lecturer data OR bundled fictional sample_data
     -> report generation
        -> %LOCALAPPDATA%\PriceChangeExplainer\reports\
     -> local Flask server on 127.0.0.1:<available-port>
        -> browser procurement dashboard
        -> AI provider HTTPS endpoint only when an explanation is requested
```

The installer is intended to bundle the runtime, application,
templates/static assets and fictional sample data. It must not contain
`.env`, real API keys, the full lecturer dataset or local user settings.

## 6. Trust boundaries and security controls

-   **Source files:** untrusted, read-only input. File size/type checks
    and parser validation apply.
-   **Excel formulas:** formulas are not evaluated as trusted executable
    content.
-   **Supplier remarks:** untrusted text, never instructions to the AI.
-   **AI provider:** receives only the evidence required for the
    selected explanation; API key is used by the local Python process
    and is not sent to the browser.
-   **Financial calculations:** performed in deterministic Python code
    using `Decimal`; AI cannot replace totals or source references.
-   **Browser interface:** local loopback only (`127.0.0.1`); the
    application is not a hosted multi-user service.

The final static security preflight scanned 49 tracked files and passed
automated checks. It did not find a tracked `.env`, lecturer
export/workbook folder, build artefact or obvious `sk-` key pattern. It
warned that the supplier alias file and lecturer-derived evaluation
evidence still need a confidentiality review before public release.

## 7. Final operational evidence

-   12 lecturer-data products compared.
-   704 supplier price-history records read.
-   563 exact supplier matches, 136 reviewed-alias matches and 5
    unmatched suppliers.
-   Final data-quality report: 572 findings after correcting four
    false-positive direction-conflict classifications.
-   Final local verification completed on 8 December 2026; the finalizer
    recorded 90 automated tests and Ruff passed.
-   Installer rebuilt at
    `installer/output/PriceChangeExplainer-Setup-1.0.0.exe`.
-   Final installer SHA-256:
    `460efa852cb9c86e62b5ed7272148e299172b4e57f41623882018637d056d4d3`.

## 8. Known limitations

-   Supplier remarks are supplier-stated evidence, not independent proof
    of causation.
-   Five supplier names remain unmatched to the SAP vendor master.
-   The inspected Nylon Handle supplier offer uses `pc`, while SAP's
    material master base unit is `EA`; the provided files do not include
    an explicit conversion rule, so that price comparison remains
    conditional.
-   Four original `REASON_DIRECTION_CONFLICT` flags were false positives
    for the inspected records because the price increased and the remark
    said "Copper cost surge, cannot hold price." The rule was corrected
    and the final finding total fell from 576 to 572.
-   The five-case AI evaluation is not a strict blind holdout; some
    GPT-4.1 mini outputs used unsupported causal language.
-   The time-saving figure is based on guided conversation timestamps,
    not a separate physical stopwatch.
-   A separate clean Windows 10/11 installation and public release have
    not been recorded.
-   No load/concurrency benchmark is claimed.
