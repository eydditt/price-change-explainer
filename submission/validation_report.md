# Scenario 1 verification | 9 December 2026

| Check | Result |
| --- | --- |
| Public offline suite | 86 tests passed. The five known-answer sample cases run through the production ranking validator with fixture responses. |
| Private offline suite | 12 tests passed using the original lecturer files and reviewed alias mapping. The checks covered all 12 product cost comparisons, source references, workbook parsing and vendor matching. |
| Private report generation | Twelve product reports and 598 quality findings. The updated classifier flags wording that states only a direction without giving a reason. Reports and the private alias file are kept locally. |
| Lint | Ruff passed on source, tests, scripts, sample generator and launcher. |
| Local Windows build | The bundled application and an Inno Setup installer were built. The bundled executable passed the sample report, product, component, quality, CSV and offline explanation smoke checks. |
| Clean Windows acceptance | A separate clean Windows 10/11 desktop test and first-run screenshot are pending. |
| Live AI | The current release was tested offline. See the historical [two-model evaluation](evaluation.md). |

See the [installer acceptance steps](../installer/README.md) and [rubric traceability](../docs/RUBRIC_TRACEABILITY.md).
