"""Local-only settings storage for the Scenario 1 desktop launcher.

Secrets are stored in the current Windows user's application-data directory,
never in the install folder, source repository, browser, or application logs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

APP_NAME = "PriceChangeExplainer"


def settings_path() -> Path:
    """Return the per-user settings path (Windows APPDATA; XDG elsewhere)."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_NAME / "settings.json"


def user_data_dir() -> Path:
    """Return a writable per-user directory for reports and AI run logs."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_NAME


def load_settings(path: str | Path | None = None) -> dict[str, Any] | None:
    target = Path(path) if path else settings_path()
    if not target.is_file():
        return None
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read settings file: {target}") from exc
    if not isinstance(payload, dict):
        raise TypeError("Settings file must contain a JSON object")
    return payload


def save_settings(payload: dict[str, Any], path: str | Path | None = None) -> Path:
    target = Path(path) if path else settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(target)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return target


def apply_settings_to_environment(payload: dict[str, Any], *, override: bool = False) -> None:
    """Environment values override settings; settings fill only unset keys."""
    mapping = {
        "PCE_AI_API_KEY": "api_key",
        "PCE_AI_PRIMARY_BASE_URL": "base_url",
        "PCE_AI_PRIMARY_MODEL": "model",
        "PCE_AI_PRIMARY_INPUT_USD_PER_MILLION": "input_usd_per_million",
        "PCE_AI_PRIMARY_OUTPUT_USD_PER_MILLION": "output_usd_per_million",
        "PCE_AI_TIMEOUT_SECONDS": "timeout_seconds",
    }
    for env_name, key in mapping.items():
        value = payload.get(key)
        if value is not None and str(value).strip() and (override or not os.environ.get(env_name)):
            os.environ[env_name] = str(value).strip()
    data_root = payload.get("data_root")
    if data_root and (override or not os.environ.get("CAPSTONE1_DATA_ROOT")):
        os.environ["CAPSTONE1_DATA_ROOT"] = str(data_root)
    report_dir = user_data_dir() / "reports"
    os.environ.setdefault("PCE_REPORT_DIR", str(report_dir))


def load_dotenv_file(path: str | Path = ".env") -> None:
    """Load simple KEY=VALUE entries without overriding real environment values."""
    target = Path(path)
    if not target.is_file():
        return
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and value and name.replace("_", "").isalnum():
            os.environ.setdefault(name, value)
