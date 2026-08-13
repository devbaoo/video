import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.stt.base import TranscriptionSegment
from app.translation.translator import SrtTranslator

LINES = [
    TranscriptionSegment(index=1, start_seconds=0.0, end_seconds=1.0, text="你好"),
    TranscriptionSegment(index=2, start_seconds=1.0, end_seconds=2.0, text="谢谢"),
]


def _valid_response(translations: list[str]):
    content = json.dumps({"translations": translations})
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def test_second_run_with_same_params_uses_cache_no_new_api_calls(db_session):
    fake_client = MagicMock()
    fake_client.chat.completions.create.return_value = _valid_response(["Xin chào", "Cảm ơn"])

    translator = SrtTranslator(fake_client, model="mock-model", tone="neutral", target_language="vi")
    first_result = translator.translate_lines(LINES, db_session)
    assert fake_client.chat.completions.create.call_count == 1

    second_translator = SrtTranslator(fake_client, model="mock-model", tone="neutral", target_language="vi")
    second_result = second_translator.translate_lines(LINES, db_session)

    assert second_result == first_result == {1: "Xin chào", 2: "Cảm ơn"}
    # Không có API call mới nào — toàn bộ dòng đã có trong TranslationCache
    assert fake_client.chat.completions.create.call_count == 1
