import io
import json

from price_change_explainer.ai_connection import check_ai_connection


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


def test_connection_test_sends_configured_model_and_accepts_choices(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data)
        captured["authorization"] = request.get_header("Authorization")
        captured["timeout"] = timeout
        return FakeResponse(b'{"choices":[{"message":{"content":"OK"}}]}')

    monkeypatch.setattr("price_change_explainer.ai_connection.open_provider", fake_urlopen)
    ok, message = check_ai_connection(
        api_key="secret-key",
        base_url="https://example.invalid/v1",
        model="model-x",
    )
    assert ok is True
    assert "successful" in message.casefold()
    assert captured["url"] == "https://example.invalid/v1/chat/completions"
    assert captured["body"]["model"] == "model-x"
    assert captured["authorization"] == "Bearer secret-key"
    assert captured["timeout"] == 15


def test_connection_test_rejects_plain_http_endpoint():
    ok, message = check_ai_connection(
        api_key="secret", base_url="http://example.invalid/v1", model="model-x"
    )
    assert ok is False
    assert "HTTPS" in message



def test_loopback_exception_requires_the_exact_host():
    ok, message = check_ai_connection(
        api_key="example", base_url="http://127.0.0.1.example.invalid/v1", model="example"
    )
    assert not ok
    assert "HTTPS" in message
