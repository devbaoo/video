from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.audio_probe import probe_audio_duration
from app.core.storage import get_episode_dir
from app.stt.base import TranscriptionSegment
from app.tts.tts_cache_repo import get_or_synthesize
from app.video.ffmpeg_runner import run_ffmpeg

# Ngưỡng đồng bộ — có thể tinh chỉnh sau khi có số liệu thực nghiệm (xem "Câu hỏi còn mở" PLAN.md).
SYNC_OK_TOLERANCE = 0.03  # ratio trong [0.97, 1.03] -> coi như khớp, không can thiệp
RATE_ADJUST_MAX_PERCENT = 30  # edge-tts rate tối đa ±30%
ATEMPO_MAX_ADDITIONAL = 0.15  # atempo bổ sung tối đa ±15% sau khi đã rate-adjust

# SrtLine trong pseudocode phase-6 doc = TranscriptionSegment của codebase này (index/start_seconds/
# end_seconds/text floats), KHÔNG phải timedelta. Xem "Nhật ký triển khai thực tế" — đã đổi doc theo.
SrtLine = TranscriptionSegment


@dataclass
class LineSyncResult:
    index: int
    audio_path: Path
    actual_start: float  # có thể khác line.start_seconds nếu đã "mượn" slack (bước 8)
    duration_seconds: float
    applied_rate_percent: int
    applied_atempo_factor: float  # 1.0 nếu không cần atempo
    sync_warning: bool
    warning_detail: str | None


def _apply_atempo(source_path: Path, factor: float, episode_id: int, line_index: int) -> Path:
    """Áp atempo lên audio đã rate-adjust. atempo > 1 = tăng tốc/rút ngắn.
    factor luôn nằm trong [1-ATEMPO_MAX_ADDITIONAL, 1+ATEMPO_MAX_ADDITIONAL] = [0.85, 1.15],
    thừa sức trong giới hạn [0.5, 2.0] của 1 filter atempo -> không cần chain nhiều instance."""
    dest_path = get_episode_dir(episode_id) / "tts_lines" / f"line{line_index}_atempo.mp3"
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        ["-i", str(source_path), "-filter:a", f"atempo={factor}", str(dest_path)],
        total_duration_seconds=0.0,
    )
    return dest_path


def _within_ok(ratio: float) -> bool:
    return 1 - SYNC_OK_TOLERANCE <= ratio <= 1 + SYNC_OK_TOLERANCE


def _within_atempo(factor: float) -> bool:
    return 1 - ATEMPO_MAX_ADDITIONAL <= factor <= 1 + ATEMPO_MAX_ADDITIONAL


def sync_line(
    line: SrtLine, next_line: SrtLine | None, voice: str, episode_id: int, db: Session
) -> LineSyncResult:
    """Đồng bộ 1 dòng thuyết minh với khung thời gian gốc theo chiến lược cascading 4 bước
    (rate -> atempo -> mượn slack -> chấp nhận lệch + cảnh báo). Xem phase-6 doc để hiểu rationale."""
    target_duration = line.end_seconds - line.start_seconds
    start = line.start_seconds

    # Bước 1-4: generate rate=0, đo, nếu khớp trong ngưỡng -> xong.
    path0, dur0 = get_or_synthesize(line.text, voice, 0, episode_id, line.index, db)
    ratio = target_duration / dur0
    if _within_ok(ratio):
        return LineSyncResult(line.index, path0, start, dur0, 0, 1.0, False, None)

    # Bước 5-6: rate-adjust, đo lại, nếu khớp -> xong.
    # edge-tts: rate DƯƠNG = đọc nhanh = ngắn lại (đã thực nghiệm, xem phase-6 doc). Nên khi
    # audio dài hơn khung (dur0 > target) phải tăng tốc -> rate DƯƠNG. Dùng (dur0/target - 1),
    # KHÔNG dùng (target/dur0 - 1) = ngược dấu (bug cũ: mock unit test không bắt được vì trả
    # duration cố định bất kể rate; chỉ smoke test edge-tts thật mới lộ). Xem phase-6 doc.
    rate_percent = int(
        max(-RATE_ADJUST_MAX_PERCENT, min(RATE_ADJUST_MAX_PERCENT, round((dur0 / target_duration - 1) * 100)))
    )
    path1, dur1 = get_or_synthesize(line.text, voice, rate_percent, episode_id, line.index, db)
    ratio2 = target_duration / dur1
    if _within_ok(ratio2):
        return LineSyncResult(line.index, path1, start, dur1, rate_percent, 1.0, False, None)

    # Bước 7: atempo bổ sung nếu trong ngưỡng.
    atempo_factor = dur1 / target_duration
    if _within_atempo(atempo_factor):
        stretched = _apply_atempo(path1, atempo_factor, episode_id, line.index)
        return LineSyncResult(
            line.index, stretched, start, target_duration, rate_percent, atempo_factor, False, None
        )

    # Bước 8: mượn khoảng lặng dòng kế tiếp.
    slack = (next_line.start_seconds - line.end_seconds) if next_line else 0.0
    if slack > 0:
        extended_target = target_duration + min(slack, dur1 - target_duration)
        atempo_factor_2 = dur1 / extended_target
        if _within_atempo(atempo_factor_2):
            stretched = _apply_atempo(path1, atempo_factor_2, episode_id, line.index)
            return LineSyncResult(
                line.index, stretched, start, extended_target, rate_percent, atempo_factor_2, False, None
            )

    # Bước 9: chấp nhận lệch, dùng trạng thái tốt nhất (rate max + atempo max), cảnh báo.
    best_effort_atempo = max(1 - ATEMPO_MAX_ADDITIONAL, min(1 + ATEMPO_MAX_ADDITIONAL, atempo_factor))
    stretched = _apply_atempo(path1, best_effort_atempo, episode_id, line.index)
    resulting_duration = dur1 / best_effort_atempo
    diff_ms = round((resulting_duration - target_duration) * 1000)
    return LineSyncResult(
        line.index,
        stretched,
        start,
        resulting_duration,
        rate_percent,
        best_effort_atempo,
        True,
        f"Lệch {diff_ms}ms so với khung gốc sau khi đã rate+atempo tối đa",
    )
