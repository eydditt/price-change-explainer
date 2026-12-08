"""Windows desktop launcher: first-run setup, local pipeline and browser UI."""
from __future__ import annotations

import argparse
import os
import sys
import threading
import tkinter as tk
import traceback
import webbrowser
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from price_change_explainer.ai_connection import check_ai_connection
from price_change_explainer.settings import (
    apply_settings_to_environment,
    load_dotenv_file,
    load_settings,
    save_settings,
    settings_path,
    user_data_dir,
)


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


def validate_data_root(value: str) -> tuple[bool, str]:
    root = Path(value).expanduser().resolve()
    required_files = [
        root / "exports" / "SAP_EXPORT_COSTED_BOM.csv",
        root / "exports" / "SE16_LFA1.txt",
        root / "exports" / "SE16_MARA.txt",
        root / "exports" / "SE16_TCURR.txt",
        root / "exports" / "SAP_EXPORT_PRICE_CONDITIONS.csv",
        root / "exports" / "SAP_EXPORT_BOM.csv",
    ]
    required_dirs = [
        root / "company_files" / "Old Product Bom",
        root / "company_files" / "price_lists",
    ]
    missing = [str(path.relative_to(root)) for path in required_files if not path.is_file()]
    missing.extend(str(path.relative_to(root)) for path in required_dirs if not path.is_dir())
    if missing:
        return False, "The selected folder is missing required files or folders:\n\n" + "\n".join(missing)
    if not any((root / "company_files" / "Old Product Bom").glob("*.xlsx")):
        return False, "No FY2025 Old Product BOM Excel files were found."
    if not any((root / "company_files" / "price_lists").glob("*.xlsx")):
        return False, "No supplier price-list Excel files were found."
    return True, "Source folders look ready."


class Launcher:
    def __init__(self, force_setup: bool = False):
        self.root = tk.Tk()
        self.root.title("Price Change Explainer")
        self.root.geometry("720x680")
        self.root.minsize(640, 600)
        self.root.protocol("WM_DELETE_WINDOW", self.stop)
        self.server = None
        self.server_thread = None
        load_dotenv_file()
        try:
            self.saved_settings = load_settings()
        except (ValueError, TypeError):
            self.saved_settings = None
        self.force_setup = force_setup
        if self.saved_settings is None or force_setup:
            self.show_setup(self.saved_settings or {})
        else:
            self.start_from_settings(self.saved_settings)

    def clear(self):
        for child in self.root.winfo_children():
            child.destroy()

    def show_setup(self, existing: dict):
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except OSError:
                traceback.print_exc()
            self.server = None
        self.clear()
        wrapper = ttk.Frame(self.root, padding=24)
        wrapper.pack(fill="both", expand=True)
        ttk.Label(wrapper, text="First-time setup", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(
            wrapper,
            text="Select your exported data or use the sample. Leave the API key blank to work offline.",
            wraplength=650,
        ).pack(anchor="w", pady=(6, 18))

        form = ttk.Frame(wrapper)
        form.pack(fill="x")
        self.vars = {
            "api_key": tk.StringVar(value=existing.get("api_key", os.getenv("PCE_AI_API_KEY", ""))),
            "base_url": tk.StringVar(value=existing.get("base_url", os.getenv("PCE_AI_PRIMARY_BASE_URL", ""))),
            "model": tk.StringVar(value=existing.get("model", os.getenv("PCE_AI_PRIMARY_MODEL", ""))),
            "input_usd_per_million": tk.StringVar(value=existing.get("input_usd_per_million", "")),
            "output_usd_per_million": tk.StringVar(value=existing.get("output_usd_per_million", "")),
            "data_root": tk.StringVar(value=existing.get("data_root", "")),
        }
        self.status_var = tk.StringVar()
        self.connection_ok = False

        def field(label: str, key: str, *, secret: bool = False):
            row = ttk.Frame(form)
            row.pack(fill="x", pady=5)
            ttk.Label(row, text=label, width=28).pack(side="left", anchor="w")
            entry = ttk.Entry(row, textvariable=self.vars[key], show="•" if secret else "")
            entry.pack(side="left", fill="x", expand=True)
            return entry

        field("AI service API key", "api_key", secret=True)
        field("OpenAI-compatible endpoint", "base_url")
        field("Model ID", "model")
        ttk.Label(wrapper, text="Advanced cost settings (optional; use the provider's published USD rates)", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(12, 2))
        field("Input USD per 1M tokens", "input_usd_per_million")
        field("Output USD per 1M tokens", "output_usd_per_million")

        ttk.Label(wrapper, text="Data folder (must contain exports and company_files)", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(14, 2))
        data_row = ttk.Frame(wrapper)
        data_row.pack(fill="x", pady=4)
        ttk.Entry(data_row, textvariable=self.vars["data_root"]).pack(side="left", fill="x", expand=True)
        ttk.Button(data_row, text="Browse…", command=self.browse_data).pack(side="left", padx=(8, 0))
        ttk.Button(wrapper, text="Use sample data", command=self.use_sample).pack(anchor="w", pady=(4, 10))

        buttons = ttk.Frame(wrapper)
        buttons.pack(fill="x", pady=(14, 8))
        self.test_button = ttk.Button(buttons, text="Test key", command=self.test_key)
        self.test_button.pack(side="left")
        self.save_button = ttk.Button(buttons, text="Save and start", command=self.save_and_start, state="disabled")
        self.save_button.pack(side="right")
        for key in ("api_key", "base_url", "model"):
            self.vars[key].trace_add("write", self.credentials_changed)
        self.credentials_changed()
        ttk.Label(wrapper, textvariable=self.status_var, wraplength=650).pack(anchor="w", pady=(8, 0))
        ttk.Label(
            wrapper,
            text=f"Settings are saved only on this computer: {settings_path()}\nThe browser never receives your full API key.",
            foreground="#555555", wraplength=650,
        ).pack(anchor="w", pady=(16, 0))

    def credentials_changed(self, *_args):
        self.connection_ok = False
        offline = not self.vars["api_key"].get().strip()
        self.save_button.configure(state="normal" if offline else "disabled")
        self.status_var.set(
            "Offline mode is ready." if offline else "Test the AI connection to enable AI explanations."
        )

    def browse_data(self):
        selected = filedialog.askdirectory(title="Select the Capstone1_student data folder")
        if selected:
            self.vars["data_root"].set(selected)

    def use_sample(self):
        sample = resource_path("sample_data")
        self.vars["data_root"].set(str(sample))

    def test_key(self):
        values = {key: variable.get().strip() for key, variable in self.vars.items()}
        self.test_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        self.status_var.set("Testing the AI connection…")

        def worker():
            ok, message = check_ai_connection(
                api_key=values["api_key"],
                base_url=values["base_url"],
                model=values["model"],
            )
            tested = (values["api_key"], values["base_url"], values["model"])
            self.root.after(0, lambda: self.finish_test(ok, message, tested))

        threading.Thread(target=worker, daemon=True).start()

    def finish_test(self, ok: bool, message: str, tested_credentials: tuple[str, str, str]):
        current = tuple(self.vars[key].get().strip() for key in ("api_key", "base_url", "model"))
        self.connection_ok = bool(ok and current == tested_credentials)
        self.status_var.set(message if current == tested_credentials else "Credentials changed while the test was running. Test again.")
        self.test_button.configure(state="normal")
        self.save_button.configure(state="normal" if self.connection_ok or not current[0] else "disabled")

    def save_and_start(self):
        if self.vars["api_key"].get().strip() and not self.connection_ok:
            messagebox.showwarning("Test required", "Test the AI key successfully before saving.")
            return
        values = {key: variable.get().strip() for key, variable in self.vars.items()}
        valid, message = validate_data_root(values["data_root"])
        if not valid:
            messagebox.showerror("Data folder not ready", message)
            return
        for key in ("input_usd_per_million", "output_usd_per_million"):
            if values[key]:
                try:
                    if float(values[key]) < 0:
                        raise ValueError
                except ValueError:
                    messagebox.showerror("Invalid cost", f"{key.replace('_', ' ')} must be a non-negative number.")
                    return
        save_settings(values)
        self.start_from_settings(values)

    def start_from_settings(self, settings: dict):
        valid, message = validate_data_root(str(settings.get("data_root", "")))
        if not valid:
            if messagebox.askyesno("Setup required", message + "\n\nOpen setup again?"):
                self.show_setup(settings)
            else:
                self.root.destroy()
            return
        for name in ("PCE_AI_API_KEY", "PCE_AI_PRIMARY_BASE_URL", "PCE_AI_PRIMARY_MODEL",
                     "PCE_AI_PRIMARY_INPUT_USD_PER_MILLION", "PCE_AI_PRIMARY_OUTPUT_USD_PER_MILLION"):
            os.environ.pop(name, None)
        apply_settings_to_environment(settings, override=True)
        os.environ["PCE_AI_DISABLED"] = "0" if settings.get("api_key") else "1"
        report_dir = user_data_dir() / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        os.environ["PCE_REPORT_DIR"] = str(report_dir)
        output = StringIO()
        try:
            from scripts.comparison_report import main as comparison_main
            from scripts.data_quality_report import main as quality_main
            with redirect_stdout(output):
                if comparison_main() != 0:
                    raise RuntimeError(output.getvalue() or "Comparison report generation failed.")
                if quality_main() != 0:
                    raise RuntimeError(output.getvalue() or "Data-quality report generation failed.")
            from werkzeug.serving import make_server

            from price_change_explainer.web_app import create_app
            self.server = make_server("127.0.0.1", 0, create_app(report_dir), threaded=True)
            self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.server_thread.start()
        except Exception as exc:  # noqa: BLE001 - Report startup errors in the setup dialog.
            details = output.getvalue()
            messagebox.showerror("Could not start", f"The application could not prepare the reports or start the local server.\n\n{exc}\n\n{details[-3000:]}")
            self.show_setup(settings)
            return

        self.clear()
        frame = ttk.Frame(self.root, padding=30)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Price Change Explainer", font=("Segoe UI", 22, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Your local procurement dashboard is running.", font=("Segoe UI", 11)).pack(anchor="w", pady=(8, 16))
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        ttk.Label(frame, text=self.url, font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(frame, text=f"Reports and AI run logs are stored in:\n{report_dir}", wraplength=640).pack(anchor="w", pady=(14, 16))
        ttk.Button(frame, text="Open dashboard", command=lambda: webbrowser.open(self.url)).pack(anchor="w")
        ttk.Button(frame, text="Change settings", command=lambda: self.show_setup(settings)).pack(anchor="w", pady=(10, 0))
        ttk.Button(frame, text="Stop application", command=self.stop).pack(anchor="w", pady=(10, 0))
        ttk.Label(frame, text="The app listens only on 127.0.0.1. Closing this launcher stops the local server.", wraplength=640, foreground="#555555").pack(anchor="w", pady=(24, 0))
        self.root.deiconify()
        webbrowser.open(self.url)

    def stop(self):
        if self.server is not None:
            try:
                self.server.shutdown()
                self.server.server_close()
            except OSError:
                traceback.print_exc()
            self.server = None
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def smoke_test(report_dir: Path) -> int:
    """Exercise the packaged sample reports and dashboard without opening windows."""
    from price_change_explainer.web_app import create_app
    from scripts.comparison_report import main as comparison_main
    from scripts.data_quality_report import main as quality_main

    report_dir.mkdir(parents=True, exist_ok=True)
    os.environ["CAPSTONE1_DATA_ROOT"] = str(resource_path("sample_data"))
    os.environ["PCE_REPORT_DIR"] = str(report_dir)
    os.environ["PCE_AI_DISABLED"] = "1"
    with (report_dir / "smoke.log").open("w", encoding="utf-8") as log, redirect_stdout(log):
        try:
            if comparison_main() or quality_main():
                raise RuntimeError("Sample report generation failed")
            with create_app(report_dir).test_client() as client:
                for path in ("/", "/products/200001", "/products/200001/components/100018",
                             "/quality", "/products/200001/report.csv"):
                    if client.get(path).status_code != 200:
                        raise RuntimeError(f"Dashboard check failed for {path}")
                response = client.post("/api/products/200001/explain")
                if response.status_code != 200 or response.json["status"] != "DETERMINISTIC_FALLBACK":
                    raise RuntimeError("Offline explanation failed")
        except Exception:  # noqa: BLE001 - Record any smoke-test failure for the build.
            traceback.print_exc(file=log)
            return 1
        print("Offline sample and dashboard checks passed.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup", action="store_true", help="Open first-run setup again")
    parser.add_argument("--smoke-test", type=Path, metavar="REPORT_DIR")
    args = parser.parse_args()
    if args.smoke_test:
        return smoke_test(args.smoke_test.resolve())
    try:
        Launcher(force_setup=args.setup).run()
        return 0
    except Exception as exc:  # noqa: BLE001 - Last-resort desktop error dialog.
        traceback.print_exc()
        try:
            messagebox.showerror("Price Change Explainer", f"The application could not start.\n\n{exc}")
        except tk.TclError:
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
