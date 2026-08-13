import anthropic
import openai

from app.core.config import get_settings
from app.translation.anthropic_adapter import AnthropicChatAdapter


def get_openrouter_client():
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY chưa cấu hình trong .env")
    if settings.openrouter_api_key.startswith("sk-ant-"):
        # Some internal Anthropic-compatible gateways sit behind a Cloudflare WAF that
        # blocks the SDK's default User-Agent (bot-fight rule) — spoof a browser/curl UA
        # to pass through, matching the working config confirmed by the user's gateway admin.
        client = anthropic.Anthropic(
            api_key=settings.openrouter_api_key,
            base_url=settings.openrouter_base_url,
            default_headers={"User-Agent": "curl/8.7.1"},
        )
        return AnthropicChatAdapter(client)
    return openai.OpenAI(base_url=settings.openrouter_base_url, api_key=settings.openrouter_api_key)
