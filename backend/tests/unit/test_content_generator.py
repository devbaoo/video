import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.export.content_generator import ContentGenerationError, generate_title_description


def _response(content: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def test_valid_json_returns_title_and_description():
    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        _response(json.dumps({"title": "Tiêu đề hấp dẫn", "description": "Mô tả ngắn."})),
    ]

    title, description = generate_title_description("some vi srt text", "kiếm hiệp", "mock-model", fake_client)

    assert title == "Tiêu đề hấp dẫn"
    assert description == "Mô tả ngắn."
    assert fake_client.chat.completions.create.call_count == 1


def test_invalid_json_then_valid_succeeds_on_retry():
    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        _response("not a json"),
        _response(json.dumps({"title": "T", "description": "D"})),
    ]

    title, description = generate_title_description("some vi srt text", "kiếm hiệp", "mock-model", fake_client)

    assert (title, description) == ("T", "D")
    assert fake_client.chat.completions.create.call_count == 2


def test_invalid_json_twice_raises_content_generation_error():
    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        _response("not a json"),
        _response("still not a json"),
    ]

    with pytest.raises(ContentGenerationError):
        generate_title_description("some vi srt text", "kiếm hiệp", "mock-model", fake_client)

    assert fake_client.chat.completions.create.call_count == 2
