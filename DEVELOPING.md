# Developer setup | Scenario 1

Use 64-bit Windows, Python 3.12.13, Git and `uv`. From Windows CMD:

~~~cmd
git clone https://github.com/eydditt/price-change-explainer.git
cd price-change-explainer
uv sync --locked
uv run python launcher.py
~~~

Select **Use sample data** and leave the key blank for an offline run. Add `--setup` to reopen setup. For optional AI from source, copy `.env.example` to `.env` and supply your provider configuration. **Test key** makes a provider request.

## Generate reports and run tests offline

~~~cmd
set "PCE_AI_DISABLED=1"
set "CAPSTONE1_DATA_ROOT=%CD%\sample_data"
set "PCE_REPORT_DIR=%CD%\.data\sample"
uv run --no-sync python -m scripts.run_pipeline
uv run --no-sync pytest
uv run --no-sync ruff check --config pyproject.toml src tests scripts launcher.py sample_data
~~~

To use authorised data, select its root folder or set `CAPSTONE1_DATA_ROOT` to it. Supply a reviewed `vendor_aliases.csv` alongside the two input folders or point `PCE_VENDOR_ALIAS_FILE` at a private alias file. The shipped alias table is empty. Store company data and reports outside the public source tree.

The optional live two-model harness is `uv run python -m scripts.evaluate_ai_models submission/unseen_questions.json`. Configure both model slots first and run it only when provider usage is authorised. The offline suite uses a fixed model response and checks the same five questions.

## Build and check the installer

Install Inno Setup 6 or 7. From Windows CMD:

~~~cmd
powershell -ExecutionPolicy Bypass -File installer\build_windows.ps1
~~~

The script pins the PyInstaller version and writes setup and SHA-256 files under `installer\output`. For offline builds with existing dependencies, pass `-PythonPath` and `-Iscc` with absolute paths. The bundled executable accepts `--smoke-test` and a writable report directory to check the packaged sample, reports, dashboard and offline explanation without opening a window. [Installer contents and acceptance steps](installer/README.md)
