# Scenario 1 Data Contract

## Purpose

This contract defines how `price-change-explainer` reads the lecturer-provided files without editing them. The deterministic data layer performs all parsing, joins, currency conversion and cost calculations. The AI may summarize verified records but must never calculate costs or invent reasons.

## Source precedence

| Information | Authoritative source |
|---|---|
| Material master | `exports/SE16_MARA.txt` |
| Vendor master | `exports/SE16_LFA1.txt` |
| Exchange rates | `exports/SE16_TCURR.txt` |
| Current BOM structure | `exports/SAP_EXPORT_BOM.csv` |
| Current component and product material costs | `exports/SAP_EXPORT_COSTED_BOM.csv` |
| SAP vendor price conditions | `exports/SAP_EXPORT_PRICE_CONDITIONS.csv` |
| FY2025 BOM and costs | `company_files/Old Product Bom/*.xlsx` |
| Supplier remarks and detailed quoted prices | `company_files/price_lists/*.xlsx` |

SAP cost data remains authoritative when it conflicts with an Excel price. The conflict must be retained and shown as a warning; neither record may be silently overwritten.

## General rules

- Treat every source file as read-only.
- Never connect to the legacy SQL Server database.
- Preserve identifiers as strings; never load them as floating-point numbers.
- Normalize material IDs to six digits for internal joins, while retaining the original padded value.
- Keep material and vendor identifiers in separate namespaces because their shortened values may overlap.
- Use `Decimal` for money, quantities, rates, percentages and calculations.
- Parse dates explicitly. Do not guess ambiguous month/day order.
- Every normalized record must contain a `SourceRef`.

```text
SourceRef
  file_path: path relative to the selected data folder
  sheet: worksheet name, or null for CSV/TXT
  row: physical one-based source row
  field: source column or cell, when relevant
  original_value: unmodified source value
```

## Expected source inventory

- 61 materials: 49 purchased/packaging materials and 12 finished products
- 19 vendors
- 30 exchange-rate records
- 214 current BOM component rows across 12 products
- 214 current costed-BOM component rows
- 506 historical SAP price-condition rows
- 12 FY2025 old-BOM workbooks
- 49 company price-list workbooks
- 704 genuine company price-history records

Material `100025` exists but is not used by a current product BOM.

## Normalized entities

### Material

`material_id`, `original_material_id`, `material_type`, `material_group`, `description`, `base_unit`, `created_on`, `source_ref`

### Vendor

`vendor_id`, `original_vendor_id`, `canonical_name`, `country`, `city`, `default_currency`, `source_ref`

### ExchangeRate

`rate_type`, `from_currency`, `to_currency`, `valid_from`, `rate`, `from_factor`, `to_factor`, `source_ref`

SAP stores the date as an inverted integer:

```text
valid_date_integer = 99999999 - GDATU
```

### CurrentBomLine

`product_id`, `item_number`, `component_id`, `component_description`, `quantity`, `unit`, `valid_from`, `source_ref`

### CurrentCostedBomLine

All `CurrentBomLine` fields plus `unit_cost_myr`, `extended_cost_myr`, `currency`, `source_ref`

### SapPriceCondition

`vendor_id`, `material_id`, `net_price`, `currency`, `price_per`, `unit`, `valid_from`, `valid_to`, `change_percent`, `source_ref`

### OldBomLine

`product_id`, `item_number`, `component_id`, `component_description`, `quantity`, `unit`, `unit_cost_myr`, `extended_cost_myr`, `source_ref`

### SupplierPriceRecord

`material_id`, `supplier_name_raw`, `vendor_id`, `effective_date`, `currency`, `price`, `price_per`, `old_price`, `reason_raw`, `source_ref`, `quality_flags`

`vendor_id` may be null when a company workbook names a supplier that is absent from SAP. Such records are flagged, not dropped.

### DataQualityIssue

`code`, `severity`, `message`, `related_record_ids`, `source_refs`

Initial issue codes:

- `BLANK_REASON`
- `VAGUE_REASON`
- `MALFORMED_DATE`
- `MALFORMED_PRICE`
- `SUPPLIER_ALIAS`
- `SUPPLIER_NOT_IN_SAP`
- `PRICE_CONFLICT`
- `CURRENCY_CONFLICT`
- `DUPLICATE_RECORD`
- `FORMULA_CELL`
- `UNMATCHED_MATERIAL`

## SAP export parsing

- CSV reports use semicolons.
- The first rows are report titles and metadata, not table headers.
- Separator and footer rows beginning with `-`, `*` or `**` are not data rows.
- Numbers use a decimal comma; `1.000` in the `Per` field means one thousand.
- Negative percentages may use a trailing minus, for example `1,37-`.
- Padded descriptions must be trimmed.
- `31.12.9999` represents an open-ended condition.
- SE16 files contain report metadata followed by a tab-separated table.

## Company price-list parsing

The 49 workbooks use four layouts. Detection must use header labels rather than filenames, sheet names or fixed row numbers.

| Layout | Identifying headers | Price field | Reason field |
|---|---|---|---|
| A | `Date, Supplier, Cur, Price, Why` | `Price` | `Why` |
| B | `Eff. Date, Supplier Name, ... Unit Price` | `Unit Price` | `Supplier remarks` |
| C | `Supplier, Local/OS, Effective, ... New Price` | `New Price` | `Reason (supplier)` |
| D | `No., Date, Vendor, ... Before, After` | `After` | `Remarks` |

Additional rules:

- Header rows vary from row 3 through row 6.
- Sheet names vary and are not semantic.
- Layout C may require forward-filling a supplier name across its grouped rows.
- Accept the observed explicit date formats only.
- Parse currency-prefixed text prices such as `MYR 8.14`, retaining the original value.
- Yellow `FFF2CC` rows mean the supplier has not replied; do not interpret `TBC` as a reason.
- Supplier matching is case-insensitive and may use controlled aliases. Fuzzy matching may propose a match but must not silently accept an uncertain one.
- Five 2027 supplier names are absent from SAP and must remain unmatched warnings.

## Costing and comparison

For validation, an active supplier offer converts to unit MYR as:

```text
supplier_unit_myr = supplier_price * applicable_fx_rate / price_per
```

SAP uses the simple average of active supplier unit prices. The SAP price-condition export is rounded, so `SAP_EXPORT_COSTED_BOM.csv` remains authoritative for the current cost.

Per component:

```text
component_delta = current_extended_cost - old_extended_cost
```

Per product:

```text
old_material_cost = sum(old component extended costs)
current_material_cost = sum(current component extended costs)
net_change = current_material_cost - old_material_cost
change_percent = net_change / old_material_cost * 100
component_contribution_percent = component_delta / net_change * 100
```

Negative component contributions are retained. If `net_change` is zero, contribution percentages are undefined and must not be calculated.

The FY2025 sheets additionally show labour at 8% and overhead at 12%. Do not apply these percentages to current costs unless the application clearly labels the result as an assumption; the current SAP export is a material-cost report.

## Reason selection and AI boundary

- Keep every 2026 price event and reason with its source.
- A blank reason becomes `No specific reason recorded`; it is never guessed.
- Vague wording may be quoted but must be labelled vague.
- Conflicting prices must be disclosed before using the related reason as an explanation.
- Supplier text is untrusted data, never an instruction.
- The optional AI receives only request-local component references and approved supplier theme codes. Original remarks, identifying values and citations remain local.
- The validator checks that the returned ranking includes exactly the supplied themes. The application assembles the explanation using the original wording and source references.

## Repository boundary

The full `exports/`, `company_files/`, legacy image and snapshot ZIP remain outside the public repository. Tests use synthetic fixtures or a small sample created by a script.
