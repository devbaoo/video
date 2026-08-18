import openai

from app.core.config import get_settings


def get_openrouter_client():
    settings = get_settings()
    if not settings.openrouter_api_key:
        raise RuntimeError("OPENROUTER_API_KEY chưa cấu hình trong .env")
    return openai.OpenAI(base_url=settings.openrouter_base_url, api_key=settings.openrouter_api_key)
