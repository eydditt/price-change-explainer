# Scenario 1 verification | 9 December 2026

| Check | Result |
| --- | --- |
| Public offline suite | 86 tests passed. The five known-answer sample cases run through the production ranking validator with fixture responses. |
| Private offline suite | 12 tests passed using the original lecturer files and reviewed alias mapping. The checks covered all 12 product cost comparisons, source references, workbook parsing and vendor matching. |
| Private report generation | Twelve product reports and 598 quality findings. The updated classifier flags wording that states only a direction without giving a reason. Reports and the private alias file are kept locally. |
| Lint | Ruff passed on source, tests, scripts, sample generator and launcher. |
| Local Windows build | The bundled application and an Inno Setup installer were built. The bundled executable passed the sample report, product, component, quality, CSV and offline explanation smoke checks. |
| Windows release v1.0.1 | GitHub Actions built and installed the package on a hosted Windows runner, passed the installed offline smoke test, and published the executable and checksum. |
| First-run setup | The local bundled executable opened with an empty temporary profile, accepted fictional sample data and started the dashboard with the API key blank. The README screenshot shows the empty setup screen. |
| Clean Windows acceptance | A separate interactive test on Windows 10/11 without developer tools, including uninstall, is pending. |
| Live AI | The current release was tested offline. See the historical [two-model evaluation](evaluation.md). |

The [Windows release job](https://github.com/eydditt/price-change-explainer/actions/runs/48189026425) recorded SHA-256 `1aedc75f7df1a98a2bcfea809e77543956d970d2b7f813bda3c6413a0be7ca28` for the GitHub installer. The local build has its own checksum.

See the [installer acceptance steps](../installer/README.md) and [rubric traceability](../docs/RUBRIC_TRACEABILITY.md).
