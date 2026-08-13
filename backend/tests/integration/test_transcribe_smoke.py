"""Smoke test: transcribe audio mẫu THẬT bằng FasterWhisperTranscriber, tính WER.
Đánh dấu @pytest.mark.smoke, không chạy mặc định (xem addopts trong pyproject.toml).

Yêu cầu fixture do người dùng tự chuẩn bị (xem docs/phase-2-stt.md mục ghi chú):
- tests/fixtures/stt_sample.wav            16kHz mono PCM WAV, ~20-30s tiếng Trung
- tests/fixtures/stt_sample_reference.txt  transcript chính xác, UTF-8

Nếu thiếu fixture, test tự skip (không fail) — chưa verify được cho tới khi có audio thật.
"""

from pathlib import Path

import jiwer
import pytest

from app.core.config import get_settings
from app.stt.faster_whisper_transcriber import FasterWhisperTranscriber

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures"
SAMPLE_WAV = FIXTURES_DIR / "stt_sample.wav"
SAMPLE_REFERENCE = FIXTURES_DIR / "stt_sample_reference.txt"

pytestmark = pytest.mark.smoke


def test_faster_whisper_transcribes_sample_within_wer_threshold():
    if not SAMPLE_WAV.exists() or not SAMPLE_REFERENCE.exists():
        pytest.skip(
            "Thiếu fixture tests/fixtures/stt_sample.wav hoặc stt_sample_reference.txt — "
            "xem ghi chú trong docs/phase-2-stt.md để tự chuẩn bị audio mẫu."
        )

    reference = SAMPLE_REFERENCE.read_text(encoding="utf-8").strip()

    transcriber = FasterWhisperTranscriber()
    result = transcriber.transcribe(SAMPLE_WAV, language="zh")
    hypothesis = "".join(segment.text for segment in result.segments)

    wer = jiwer.wer(reference, hypothesis)

    assert wer < get_settings().wer_threshold
