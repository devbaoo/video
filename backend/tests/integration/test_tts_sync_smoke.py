"""Smoke test full pipeline TTS + đồng bộ, gọi edge-tts THẬT (miễn phí, cần mạng).

@pytest.mark.smoke -> không chạy mặc định. Chạy: `pytest -v -m smoke -k tts_sync`.

Chạy các building block thật (sync_line real edge-tts + real ffmpeg atempo/amix) để tạo narration.wav
mà KHÔNG cần file video nguồn — total_duration lấy từ dòng cuối cùng của SRT thay vì probe video
(generate_narration full cần RAW_VIDEO asset để probe; ở đây ta test riêng phần TTS+sync+mux, xem
"Nhật ký triển khai thực tế" phase-6 doc). Đo lệch ms thật cho từng dòng không warning: phải ≤ ±200ms.
"""
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

FIXTURE = Path(__file__).parent.parent / "fixtures" / "tts_sample_vi.srt"
VOICE = "vi-VN-HoaiMyNeural"
DRIFT_TOLERANCE_MS = 200

logger = logging.getLogger(__name__)


@pytest.fixture()
def tmp_storage(monkeypatch, tmp_path):
    # Route mọi get_episode_dir() (trong cache_repo + sync_adjuster) sang tmp_path.
    monkeypatch.setattr(
        "app.core.storage.get_settings", lambda: SimpleNamespace(storage_dir=str(tmp_path))
    )
    return tmp_path


@pytest.mark.smoke
def test_full_tts_sync_pipeline_drift_within_tolerance(tmp_storage, db_session):
    from app.core.audio_probe import probe_audio_duration
    from app.stt.base import parse_srt_segments
    from app.tts.audio_muxer import build_narration_track
    from app.tts.sync_adjuster import sync_line

    lines = parse_srt_segments(FIXTURE.read_text(encoding="utf-8"))
    assert len(lines) >= 10

    episode_id = 999
    results = []
    for i, line in enumerate(lines):
        next_line = lines[i + 1] if i + 1 < len(lines) else None
        results.append(sync_line(line, next_line, VOICE, episode_id, db_session))

    warnings = [r for r in results if r.sync_warning]
    logger.warning("Dòng có sync_warning=%d/%d:", len(warnings), len(results))
    for r in warnings:
        logger.warning("  line %d: %s", r.index, r.warning_detail)

    # Đo lệch thật cho từng dòng KHÔNG warning. So với duration MÀ THUẬT TOÁN NHẮM TỚI
    # (r.duration_seconds) — với dòng bình thường = đúng khung gốc; với dòng "mượn slack" (bước 8)
    # thì dài hơn khung gốc là CỐ Ý (lấp vào khoảng lặng của dòng kế, chưa tới lượt nó nói). Đây mới
    # là tín hiệu thật: rate+atempo có render ra đúng độ dài dự định không (≤ ±200ms). Đồng thời
    # xác nhận đa số dòng nhắm đúng khung gốc (chỉ ít dòng phải mượn slack).
    borrowed_slack = 0
    for r in results:
        if r.sync_warning:
            continue
        orig_target = next(ln.end_seconds - ln.start_seconds for ln in lines if ln.index == r.index)
        actual = probe_audio_duration(r.audio_path)
        drift_ms = abs(actual - r.duration_seconds) * 1000
        logger.info(
            "line %d: intended=%.3fs actual=%.3fs drift=%.0fms (orig_slot=%.3fs)",
            r.index, r.duration_seconds, actual, drift_ms, orig_target,
        )
        assert drift_ms <= DRIFT_TOLERANCE_MS, (
            f"line {r.index} lệch {drift_ms:.0f}ms > {DRIFT_TOLERANCE_MS}ms (render sai độ dài dự định)"
        )
        if abs(r.duration_seconds - orig_target) > 0.05:
            borrowed_slack += 1
    non_warning = sum(1 for r in results if not r.sync_warning)
    logger.info("Dòng không warning=%d, trong đó mượn slack=%d", non_warning, borrowed_slack)
    # Với fixture đã canh khung ~0.9-1.0x độ dài đọc thật, đa số dòng phải khớp thẳng khung gốc,
    # không phải dòng nào cũng mượn slack (nếu ngược lại -> rate-adjust sai hướng như bug cũ).
    assert borrowed_slack <= non_warning // 2

    # Ghép thành narration.wav thật. `-t total_duration` chỉ CẮT trần (không vượt độ dài video),
    # KHÔNG đệm im lặng cuối: track kết thúc ở audio dòng cuối cùng phát ra (đúng thiết kế — Phase 7
    # trộn với video bằng duration=first nên không cần đệm đuôi). Kỳ vọng: dài ≈ điểm kết dòng cuối
    # và KHÔNG vượt total_duration.
    total_duration = lines[-1].end_seconds + 1.0
    last_spoken_end = max(r.actual_start + r.duration_seconds for r in results)
    dest = tmp_storage / "narration.wav"
    build_narration_track(results, total_duration, dest)
    assert dest.exists()
    narration_dur = probe_audio_duration(dest)
    assert narration_dur <= total_duration + 0.1
    assert narration_dur == pytest.approx(last_spoken_end, abs=0.5)


@pytest.mark.smoke
def test_edge_tts_rate_to_duration_mapping(tmp_storage):
    """Thực nghiệm câu hỏi mở (PLAN.md): edge-tts rate=X% làm audio ngắn/dài đi bao nhiêu %.

    In ra tỉ lệ thực tế để ghi vào phase-6 doc / CHANGELOG. Assert lỏng: rate dương -> ngắn hơn,
    rate âm -> dài hơn (kiểm tra dấu, không ghim con số cụ thể vì phụ thuộc engine)."""
    from app.core.audio_probe import probe_audio_duration
    from app.tts.edge_tts_synthesizer import EdgeTtsSynthesizer

    text = "Đây là một câu tiếng Việt dùng để đo tốc độ đọc của giọng thuyết minh."
    synth = EdgeTtsSynthesizer()
    durations = {}
    for rate in (-30, -15, 0, 15, 30):
        dest = tmp_storage / f"rate_{rate}.mp3"
        synth.synthesize_sync(text, VOICE, rate, dest)
        durations[rate] = probe_audio_duration(dest)

    base = durations[0]
    logger.warning("edge-tts rate -> duration mapping (base rate=0: %.3fs):", base)
    for rate in (-30, -15, 0, 15, 30):
        delta_pct = (durations[rate] - base) / base * 100
        logger.warning("  rate=%+d%% -> %.3fs (%+.1f%% so với base)", rate, durations[rate], delta_pct)

    # Dấu: rate dương làm đọc nhanh hơn -> ngắn hơn; rate âm -> dài hơn.
    assert durations[30] < base < durations[-30]
