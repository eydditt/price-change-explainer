"""Small, bounded connectivity check for the first-run setup dialog."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from .ai_explainer import open_provider, valid_provider_url


def check_ai_connection(
    *, api_key: str, base_url: str, model: str, timeout_seconds: int = 15
) -> tuple[bool, str]:
    """Test an OpenAI-compatible chat endpoint without logging or echoing secrets."""
    key = api_key.strip()
    base = base_url.strip().rstrip("/")
    model_name = model.strip()
    if not key or not base or not model_name:
        return False, "Enter an API key, endpoint URL and model name."
    if not valid_provider_url(base):
        return False, "The endpoint must use HTTPS (or localhost for testing)."
    endpoint = base if base.endswith("/chat/completions") else base + "/chat/completions"
    body = {
        "model": model_name,
        "messages": [{"role": "user", "content": "Reply with OK."}],
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with open_provider(request, timeout=max(1, min(timeout_seconds, 30))) as response:
            raw = response.read(256_000)
        parsed = json.loads(raw.decode("utf-8"))
        if not isinstance(parsed, dict) or not parsed.get("choices"):
            return False, "The endpoint responded, but did not return a chat completion."
        return True, "Connection successful. The endpoint accepted the key and model."
    except urllib.error.HTTPError as exc:
        # Do not display provider response bodies: they can contain account details.
        if exc.code in (401, 403):
            return False, "The key was rejected. Check the key and try again."
        if exc.code == 404:
            return False, "The endpoint or model was not found. Check the endpoint and model ID."
        if exc.code == 429:
            return False, "The provider rate-limited this test or the account has no available quota."
        return False, f"The provider returned HTTP {exc.code}. Check the endpoint settings."
    except (urllib.error.URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError):
        return False, "Could not reach the AI endpoint. Check your internet connection and endpoint URL."
