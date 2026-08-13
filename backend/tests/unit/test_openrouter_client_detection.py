import openai

from app.core.config import get_settings
from app.translation import openrouter_client
from app.translation.anthropic_adapter import AnthropicChatAdapter


class FakeAnthropic:
    def __init__(self, api_key, base_url, default_headers=None):
        self.api_key = api_key
        self.base_url = base_url
        self.default_headers = default_headers


def test_anthropic_style_key_returns_anthropic_adapter(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-ant-api03-fake-key")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://gateway.example.com")
    get_settings.cache_clear()
    monkeypatch.setattr(openrouter_client.anthropic, "Anthropic", FakeAnthropic)

    client = openrouter_client.get_openrouter_client()

    assert isinstance(client, AnthropicChatAdapter)
    assert client.chat.completions._client.api_key == "sk-ant-api03-fake-key"
    assert client.chat.completions._client.base_url == "https://gateway.example.com"
    assert client.chat.completions._client.default_headers == {"User-Agent": "curl/8.7.1"}
    get_settings.cache_clear()


def test_non_anthropic_key_returns_openai_client(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-fake-key")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    get_settings.cache_clear()
    called = {}
    monkeypatch.setattr(openrouter_client.anthropic, "Anthropic", lambda **kwargs: called.setdefault("anthropic", True))

    client = openrouter_client.get_openrouter_client()

    assert isinstance(client, openai.OpenAI)
    assert "anthropic" not in called
    get_settings.cache_clear()


def test_missing_key_raises_runtime_error(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    get_settings.cache_clear()

    try:
        openrouter_client.get_openrouter_client()
        assert False, "expected RuntimeError"
    except RuntimeError:
        pass
    finally:
        get_settings.cache_clear()
