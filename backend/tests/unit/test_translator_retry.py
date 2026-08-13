import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.stt.base import TranscriptionSegment
from app.translation.translator import SrtTranslator, TranslationError

LINES = [
    TranscriptionSegment(index=1, start_seconds=0.0, end_seconds=1.0, text="你好"),
    TranscriptionSegment(index=2, start_seconds=1.0, end_seconds=2.0, text="谢谢"),
]


def _response(content: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _valid_response(translations: list[str]):
    return _response(json.dumps({"translations": translations}))


def test_invalid_json_then_valid_succeeds_on_retry(db_session):
    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        _response("not a json"),
        _valid_response(["Xin chào", "Cảm ơn"]),
    ]

    translator = SrtTranslator(fake_client, model="mock-model", tone="neutral", target_language="vi")
    result = translator.translate_lines(LINES, db_session)

    assert result == {1: "Xin chào", 2: "Cảm ơn"}
    assert fake_client.chat.completions.create.call_count == 2


def test_wrong_translation_count_twice_raises_translation_error(db_session):
    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        _valid_response(["only one"]),
        _valid_response(["only one"]),
    ]

    translator = SrtTranslator(fake_client, model="mock-model", tone="neutral", target_language="vi")

    with pytest.raises(TranslationError) as exc_info:
        translator.translate_lines(LINES, db_session)

    assert "1" in str(exc_info.value)
    assert "2" in str(exc_info.value)
    assert fake_client.chat.completions.create.call_count == 2
