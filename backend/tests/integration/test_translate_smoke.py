"""Smoke test: gọi OpenRouter API thật để dịch 1 đoạn SRT ngắn. Đánh dấu @pytest.mark.smoke,
không chạy mặc định (xem addopts trong pyproject.toml). Cần biến môi trường OPENROUTER_API_KEY
hợp lệ — nếu thiếu thì skip. Model dùng cho smoke test lấy từ biến môi trường TEST_TRANSLATION_MODEL,
mặc định `openai/gpt-4o-mini` (rẻ, có sẵn trên OpenRouter) vì `model` là tham số request bắt buộc,
không có default trong settings (mỗi request người dùng tự chọn model qua UI).
"""

import os

import pytest

from app.core.config import get_settings
from app.stt.base import TranscriptionSegment
from app.translation.openrouter_client import get_openrouter_client
from app.translation.translator import SrtTranslator

pytestmark = pytest.mark.smoke

TEST_MODEL = os.environ.get("TEST_TRANSLATION_MODEL", "openai/gpt-4o-mini")

LINES = [
    TranscriptionSegment(index=1, start_seconds=0.0, end_seconds=1.5, text="你好，欢迎回家。"),
    TranscriptionSegment(index=2, start_seconds=1.5, end_seconds=3.0, text="今天天气真好。"),
]


def test_translate_lines_real_openrouter_call(db_session):
    settings = get_settings()
    if not settings.openrouter_api_key:
        pytest.skip("OPENROUTER_API_KEY chưa cấu hình — không thể chạy smoke test dịch thật")

    client = get_openrouter_client()
    translator = SrtTranslator(client, model=TEST_MODEL, tone="neutral", target_language="vi")

    result = translator.translate_lines(LINES, db_session)

    assert set(result.keys()) == {1, 2}
    for text in result.values():
        print(f"[smoke translate] {text!r}")
        assert isinstance(text, str) and text.strip()
