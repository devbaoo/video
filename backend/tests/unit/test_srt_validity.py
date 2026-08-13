import srt
import pytest

from app.services.transcribe_service import _validate_srt_file
from app.stt.base import TranscriptionResult, TranscriptionSegment


def _make_result(segments):
    return TranscriptionResult(segments=segments, language="zh")


def test_to_srt_string_parses_back_and_is_ordered():
    result = _make_result([
        TranscriptionSegment(index=1, start_seconds=0.0, end_seconds=2.0, text="你好"),
        TranscriptionSegment(index=2, start_seconds=2.5, end_seconds=5.0, text="世界"),
        TranscriptionSegment(index=3, start_seconds=5.5, end_seconds=8.0, text="再见"),
    ])

    srt_string = result.to_srt_string()
    parsed = list(srt.parse(srt_string))

    assert len(parsed) == 3
    assert parsed[0].content == "你好"
    for i in range(len(parsed) - 1):
        assert parsed[i].end.total_seconds() <= parsed[i + 1].start.total_seconds()


def test_validate_srt_file_accepts_non_overlapping(tmp_path):
    result = _make_result([
        TranscriptionSegment(index=1, start_seconds=0.0, end_seconds=2.0, text="a"),
        TranscriptionSegment(index=2, start_seconds=2.0, end_seconds=4.0, text="b"),
    ])
    path = tmp_path / "ok.srt"
    path.write_text(result.to_srt_string(), encoding="utf-8")

    _validate_srt_file(path)  # không raise


def test_validate_srt_file_raises_on_overlap(tmp_path):
    result = _make_result([
        TranscriptionSegment(index=1, start_seconds=0.0, end_seconds=3.0, text="a"),
        TranscriptionSegment(index=2, start_seconds=2.0, end_seconds=4.0, text="b"),
    ])
    path = tmp_path / "overlap.srt"
    path.write_text(result.to_srt_string(), encoding="utf-8")

    with pytest.raises(ValueError, match="overlap"):
        _validate_srt_file(path)
