import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.stt.base import parse_srt_segments
from app.translation.translator import SrtTranslator

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"


def _fake_response(translations: list[str]):
    content = json.dumps({"translations": translations})
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def test_translate_lines_matches_snapshot(db_session):
    srt_content = (FIXTURES_DIR / "translation_sample.srt").read_text(encoding="utf-8")
    snapshot = json.loads((FIXTURES_DIR / "translation_snapshot.json").read_text(encoding="utf-8"))
    expected = {int(k): v for k, v in snapshot.items()}

    lines = parse_srt_segments(srt_content)
    ordered_translations = [expected[line.index] for line in lines]

    fake_client = MagicMock()
    fake_client.chat.completions.create.return_value = _fake_response(ordered_translations)

    translator = SrtTranslator(fake_client, model="mock-model", tone="neutral", target_language="vi")
    result = translator.translate_lines(lines, db_session)

    assert result == expected
    # 10 dòng, translation_batch_size mặc định = 10 -> đúng 1 batch -> đúng 1 lần gọi API
    assert fake_client.chat.completions.create.call_count == 1
