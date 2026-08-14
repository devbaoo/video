"""Test thuật toán đồng bộ cascading — file QUAN TRỌNG NHẤT của Phase 6.

Mock `get_or_synthesize` (trả (fake_path, fake_duration) theo kịch bản, KHÔNG gọi edge-tts thật)
và `_apply_atempo` (trả path giả, KHÔNG chạy ffmpeg thật) để test thuần control-flow của 5 nhánh.
"""
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.stt.base import TranscriptionSegment
from app.tts import sync_adjuster
from app.tts.sync_adjuster import (
    ATEMPO_MAX_ADDITIONAL,
    LineSyncResult,
    _within_atempo,
    sync_line,
)


def _line(index: int, start: float, end: float, text: str = "câu mẫu") -> TranscriptionSegment:
    return TranscriptionSegment(index=index, start_seconds=start, end_seconds=end, text=text)


@pytest.fixture()
def patched(monkeypatch):
    """Trả về (get_mock, atempo_mock) đã patch vào module sync_adjuster."""
    get_mock = MagicMock()
    atempo_mock = MagicMock(return_value=Path("/fake/atempo.mp3"))
    monkeypatch.setattr(sync_adjuster, "get_or_synthesize", get_mock)
    monkeypatch.setattr(sync_adjuster, "_apply_atempo", atempo_mock)
    return get_mock, atempo_mock


def test_case_a_first_gen_within_tolerance_no_adjust(patched):
    get_mock, atempo_mock = patched
    # target=5.0, dur0=5.0 -> ratio 1.0 trong ngưỡng 3% -> xong ngay.
    get_mock.side_effect = [(Path("/fake/line0.mp3"), 5.0)]

    result = sync_line(_line(1, 0.0, 5.0), None, "vi-VN-HoaiMyNeural", episode_id=1, db=None)

    assert result.applied_rate_percent == 0
    assert result.applied_atempo_factor == 1.0
    assert result.sync_warning is False
    assert get_mock.call_count == 1  # chỉ generate rate=0 đúng 1 lần
    atempo_mock.assert_not_called()


def test_case_b_rate_adjust_fixes_within_tolerance(patched):
    get_mock, atempo_mock = patched
    # target=5.0, dur0=4.0 (ratio 1.25 -> lệch) -> rate; dur1=5.0 (ratio2 1.0 -> khớp).
    get_mock.side_effect = [(Path("/fake/line0.mp3"), 4.0), (Path("/fake/line0_rate.mp3"), 5.0)]

    result = sync_line(_line(1, 0.0, 5.0), None, "voice", episode_id=1, db=None)

    assert result.sync_warning is False
    assert result.applied_rate_percent != 0
    assert result.applied_atempo_factor == 1.0
    assert get_mock.call_count == 2  # rate=0 rồi rate=X
    atempo_mock.assert_not_called()


def test_case_c_atempo_within_range(patched):
    get_mock, atempo_mock = patched
    # target=5.0, dur0=4.0 -> rate; dur1=5.5 (ratio2 0.909 lệch); atempo_factor=5.5/5.0=1.1 trong [0.85,1.15].
    get_mock.side_effect = [(Path("/fake/line0.mp3"), 4.0), (Path("/fake/line0_rate.mp3"), 5.5)]

    result = sync_line(_line(1, 0.0, 5.0), None, "voice", episode_id=1, db=None)

    assert result.sync_warning is False
    atempo_mock.assert_called_once()
    factor_arg = atempo_mock.call_args.args[1]
    assert factor_arg == pytest.approx(5.5 / 5.0)  # công thức dur1/target_duration
    assert result.applied_atempo_factor == pytest.approx(1.1)


def test_case_d_borrow_slack_from_next_line(patched):
    get_mock, atempo_mock = patched
    # target=5.0 (0..5), next_line start=6.5 -> slack=1.5; dur0=4.0 -> rate; dur1=7.0.
    # atempo_factor=7/5=1.4 (ngoài range) -> mượn slack: extended=5+min(1.5,2.0)=6.5, factor2=7/6.5≈1.077 trong range.
    get_mock.side_effect = [(Path("/fake/line0.mp3"), 4.0), (Path("/fake/line0_rate.mp3"), 7.0)]

    result = sync_line(_line(1, 0.0, 5.0), _line(2, 6.5, 9.0), "voice", episode_id=1, db=None)

    assert result.sync_warning is False
    assert result.actual_start == 0.0  # mượn slack không đổi điểm bắt đầu
    assert result.duration_seconds == pytest.approx(6.5)  # gần extended_target
    atempo_mock.assert_called_once()
    assert atempo_mock.call_args.args[1] == pytest.approx(7.0 / 6.5)


def test_case_e_no_slack_sets_warning(patched):
    get_mock, atempo_mock = patched
    # target=5.0, next_line=None; dur0=4.0 -> rate; dur1=8.0; atempo 1.6 ngoài range; không slack -> warning.
    get_mock.side_effect = [(Path("/fake/line0.mp3"), 4.0), (Path("/fake/line0_rate.mp3"), 8.0)]

    result = sync_line(_line(1, 0.0, 5.0), None, "voice", episode_id=1, db=None)

    assert result.sync_warning is True
    assert result.warning_detail is not None
    assert re.search(r"\d+ms", result.warning_detail)
    # best-effort atempo bị clamp về biên 1.15
    assert result.applied_atempo_factor == pytest.approx(1 + ATEMPO_MAX_ADDITIONAL)


def test_atempo_formula_and_range_check_sign():
    # target=5.0, dur1=6.0 -> atempo_factor = 1.2, PHẢI nằm ngoài ATEMPO_MAX_ADDITIONAL=0.15.
    assert 6.0 / 5.0 == pytest.approx(1.2)
    assert not _within_atempo(1.2)  # 1.2 > 1.15 -> ngoài range (bắt lỗi <= vs < / sai dấu)
    assert _within_atempo(1.15)  # đúng biên trên vẫn được chấp nhận
    assert _within_atempo(0.85)  # đúng biên dưới


def test_rate_sign_speeds_up_when_audio_too_long(patched):
    # Regression cho bug ngược dấu: dur0=6.0 > target=5.0 (audio DÀI hơn khung) -> phải TĂNG TỐC
    # đọc -> edge-tts rate DƯƠNG. Công thức đúng (dur0/target-1)*100 = +20. Bug cũ (target/dur0-1)
    # cho -17 (chậm lại -> dài thêm, sai hướng). Mock trả dur1 khớp để dừng ở bước rate.
    get_mock, atempo_mock = patched
    get_mock.side_effect = [(Path("/fake/l0.mp3"), 6.0), (Path("/fake/l1.mp3"), 5.0)]

    result = sync_line(_line(1, 0.0, 5.0), None, "voice", episode_id=1, db=None)

    assert result.applied_rate_percent > 0
    assert result.applied_rate_percent == pytest.approx(20)


def test_rate_sign_slows_down_when_audio_too_short(patched):
    # dur0=4.0 < target=5.0 (audio NGẮN hơn khung) -> phải CHẬM LẠI -> rate ÂM = (4/5-1)*100 = -20.
    get_mock, atempo_mock = patched
    get_mock.side_effect = [(Path("/fake/l0.mp3"), 4.0), (Path("/fake/l1.mp3"), 5.0)]

    result = sync_line(_line(1, 0.0, 5.0), None, "voice", episode_id=1, db=None)

    assert result.applied_rate_percent < 0
    assert result.applied_rate_percent == pytest.approx(-20)


def test_atempo_factor_1_2_lands_in_warning_not_clean_atempo(patched):
    get_mock, atempo_mock = patched
    # dur1=6.0, target=5.0 -> atempo_factor 1.2 ngoài range, không slack -> nhánh warning (không phải atempo sạch).
    get_mock.side_effect = [(Path("/fake/line0.mp3"), 4.0), (Path("/fake/line0_rate.mp3"), 6.0)]

    result = sync_line(_line(1, 0.0, 5.0), None, "voice", episode_id=1, db=None)

    assert result.sync_warning is True
    assert result.applied_atempo_factor == pytest.approx(1.15)  # bị clamp, KHÔNG phải 1.2 sạch
    assert isinstance(result, LineSyncResult)
