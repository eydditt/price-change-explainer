import json

from price_change_explainer.settings import (
    apply_settings_to_environment,
    load_settings,
    save_settings,
)


def test_settings_round_trip_uses_json_and_preserves_paths(tmp_path):
    target = tmp_path / "settings.json"
    payload = {
        "api_key": "test-secret",
        "base_url": "https://example.invalid/v1",
        "model": "sample-model",
        "data_root": "C:/Capstone1_student",
    }
    save_settings(payload, target)
    assert load_settings(target) == payload
    assert json.loads(target.read_text(encoding="utf-8"))["api_key"] == "test-secret"


def test_environment_values_override_saved_settings(monkeypatch):
    monkeypatch.setenv("PCE_AI_PRIMARY_MODEL", "environment-model")
    monkeypatch.delenv("PCE_AI_PRIMARY_BASE_URL", raising=False)
    monkeypatch.delenv("PCE_AI_API_KEY", raising=False)
    monkeypatch.delenv("CAPSTONE1_DATA_ROOT", raising=False)
    apply_settings_to_environment({
        "api_key": "saved-secret",
        "base_url": "https://saved.example/v1",
        "model": "saved-model",
        "data_root": "C:/data",
    })
    assert __import__("os").environ["PCE_AI_PRIMARY_MODEL"] == "environment-model"
    assert __import__("os").environ["PCE_AI_PRIMARY_BASE_URL"] == "https://saved.example/v1"
    assert __import__("os").environ["PCE_AI_API_KEY"] == "saved-secret"
    assert __import__("os").environ["CAPSTONE1_DATA_ROOT"] == "C:/data"


def test_dotenv_load_does_not_override_process_environment(tmp_path, monkeypatch):
    from price_change_explainer.settings import load_dotenv_file

    env_file = tmp_path / ".env"
    env_file.write_text("PCE_AI_PRIMARY_MODEL=from-file\nPCE_AI_API_KEY='sample-secret'\n", encoding="utf-8")
    monkeypatch.setenv("PCE_AI_PRIMARY_MODEL", "from-process")
    monkeypatch.delenv("PCE_AI_API_KEY", raising=False)
    load_dotenv_file(env_file)
    assert __import__("os").environ["PCE_AI_PRIMARY_MODEL"] == "from-process"
    assert __import__("os").environ["PCE_AI_API_KEY"] == "sample-secret"


def test_launcher_saved_settings_can_replace_environment_values(monkeypatch):
    monkeypatch.setenv("PCE_AI_PRIMARY_MODEL", "old-model")
    from price_change_explainer.settings import apply_settings_to_environment

    apply_settings_to_environment({"model": "new-model"}, override=True)
    assert __import__("os").environ["PCE_AI_PRIMARY_MODEL"] == "new-model"
