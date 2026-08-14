from pathlib import Path

from app.tts.audio_muxer import build_narration_filter_complex
from app.tts.sync_adjuster import LineSyncResult


def _result(index: int, start: float) -> LineSyncResult:
    return LineSyncResult(
        index=index,
        audio_path=Path(f"/fake/line{index}.mp3"),
        actual_start=start,
        duration_seconds=1.0,
        applied_rate_percent=0,
        applied_atempo_factor=1.0,
        sync_warning=False,
        warning_detail=None,
    )


def test_filter_has_adelay_per_line_at_correct_offset():
    results = [_result(1, 0.0), _result(2, 2.5), _result(3, 5.1)]

    filter_str = build_narration_filter_complex(results)

    # adelay theo actual_start (ms), cả 2 kênh L|R.
    assert "[0:a]adelay=0|0[a0]" in filter_str
    assert "[1:a]adelay=2500|2500[a1]" in filter_str
    assert "[2:a]adelay=5100|5100[a2]" in filter_str


def test_filter_amix_then_volume_compensation():
    results = [_result(1, 0.0), _result(2, 2.5), _result(3, 5.1)]

    filter_str = build_narration_filter_complex(results)

    # amix của 3 input rồi nhân bù volume=3 (bắt lỗi quên nhân bù -> tiếng bị nhỏ).
    assert "[a0][a1][a2]amix=inputs=3:duration=longest:dropout_transition=0,volume=3[narration]" in filter_str


def test_single_line_volume_matches_input_count():
    filter_str = build_narration_filter_complex([_result(1, 1.234)])

    assert "[0:a]adelay=1234|1234[a0]" in filter_str
    assert "[a0]amix=inputs=1:duration=longest:dropout_transition=0,volume=1[narration]" in filter_str
