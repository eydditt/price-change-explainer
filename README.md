# Price Change Explainer | Scenario 1

A read-only Windows prototype for procurement teams investigating changes in product material cost between the FY2025 BOM and the FY2026 SAP costed BOM.

**Author** · eydditt

## Which scenario fits you?

Scenario 1 fits teams that collect prices by email, maintain Excel supplier lists and export SAP reports. Scenario 2 adds a supplier portal for structured submissions and approvals. [Scenario 2 repository](https://github.com/eydditt/price-change-explainer-extended)

## Problem and scope

Procurement and item managers look across exports and workbooks to find what changed, calculate each component's contribution and trace supplier remarks. The prototype brings these steps into one product view. It reads exported files and leaves the legacy SAP installation and original files intact.

The prototype includes SAP and Excel parsing, vendor matching, component comparisons, a data-quality view, CSV downloads and optional AI theme ranking. Org-wide accounts, approvals, live SAP integration and scheduled refreshes are outside the prototype.

## Install and use on Windows

1. Download the Windows setup executable and matching SHA-256 file. [GitHub Releases](https://github.com/eydditt/price-change-explainer/releases/tag/v1.0.1)
2. Install and open **Price Change Explainer**. The installer includes its own Python runtime.
3. Select the folder containing `exports` and `company_files`, or choose **Use sample data**. Leave the API key empty to work offline. For optional AI, enter your provider's HTTPS endpoint, model and key, then choose **Test key**.
4. Choose **Save and start**. Open a product, then a component to check supplier wording, workbook, sheet and row. Use **Data quality** to review warnings.

![First-time setup with an empty API key](docs/first-run.jpg)

See the [installer acceptance checklist](installer/README.md) and [verification record](submission/validation_report.md).

## Architecture

![Data flow from exported SAP and Excel files to the local procurement dashboard](docs/architecture.png)

Python performs the comparison using decimal arithmetic. The local dashboard joins each movement to the available supplier evidence. The optional model receives request-local component references and approved theme codes. The application validates the rankings and attaches original wording, costs and citations locally. [Architecture and data flow](ARCHITECTURE.md)

## Run from source

~~~cmd
uv sync --locked
uv run python launcher.py
uv run pytest
~~~

Use Python 3.12.13 and `uv`. [Developer setup and commands](DEVELOPING.md)

## Example from the fictional sample

The sample Electric Kettle rises by **MYR 3.0000**. Component `100018` contributes **MYR 1.0000**. Its supplier price list records “Stainless steel coil price increase” and “USD stronger against MYR”. The component view shows both suppliers and their worksheet rows. Component `100040` rises by **MYR 0.5000** with no confirmed specific supplier reason in the available records.

## Time saved

| Step | Guided manual time |
| --- | ---: |
| Find current SAP export | 0:25 |
| Find old BOM | 0:21 |
| Compare components and contributions | 0:41 |
| Find current supplier remarks | 0:26 |
| Check source references | 0:21 |
| **Total recorded manual intervals** | **2:14** |
| **Prototype review with reports already generated** | **0:23** |

The recorded intervals differ by **1:51 (82.84%)**. This was one guided session timed from conversation messages. It excluded gaps between manual steps and excluded report generation from the prototype interval.

## Evidence and limits

- [Evaluation](submission/evaluation.md) covers the earlier two-model comparison and five reproducible cases for the current release.
- [Historical costs and fallback](submission/cost_estimate.md) covers token usage, pricing and volume assumptions.
- [Rubric traceability](docs/RUBRIC_TRACEABILITY.md) and the [data contract](docs/DATA_CONTRACT.md) describe the supported inputs and evidence.

Use SAP costed-BOM amounts for FY2026 material costs. Supplier remarks are reported context. Check conflicting prices, supplier matches, units or currencies and any blank, vague or pending reasons before using the result in a procurement decision.

## Security

Inputs have type and size limits. Excel formulas are rejected and workbooks are bounded before parsing. Supplier text stays local and is rendered as text. The dashboard listens on loopback and checks the request host and origin. Keep optional credentials in your user profile or ignored `.env` and use a trusted provider address. The public sample and installer use fictional data.

## Improvement plan

First, have procurement review missing and ambiguous supplier reasons and maintain an approved alias list. Add fixtures for new formats and record unit and currency conversions consistently. Then evaluate on genuinely unseen products and repeat the end-to-end timing with the same start and stop conditions. A wider rollout would require an owner for file refreshes and exception review.

## Demo video

Scenario 1 demonstration of the running application using the public sample dataset, with English explanatory subtitles. The explanation shown uses the deterministic offline fallback rather than a live AI request.

https://github.com/user-attachments/assets/143009ac-4220-43a0-b18a-c2c30a11dd0c

## AI assistance

ChatGPT and Codex assisted with implementation review, tests, installer preparation and documentation.

## Licence

MIT. [Licence terms](LICENSE)
