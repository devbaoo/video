from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.storage import get_episode_dir
from app.stt.base import TranscriptionSegment
from app.tts.tts_cache_repo import get_or_synthesize

SrtLine = TranscriptionSegment

UNIFORM_TTS_RATE = 0  # ALL lines use same rate (natural speed) for consistency
MAX_VIDEO_SLOWDOWN = 0.15  # video chậm tối đa 15% (0.85x speed)
CONDENSE_THRESHOLD = 0.25  # condense text nếu overflow > 25% SAU KHI đã tính video slowdown


@dataclass
class LineSyncResult:
    index: int
    audio_path: Path
    actual_start: float
    duration_seconds: float
    overflow_ratio: float  # (tts_dur - target_dur) / target_dur; >0 = overflow


def sync_line(
    line: SrtLine, next_line: SrtLine | None, voice: str, episode_id: int, db: Session
) -> LineSyncResult:
    """Generate TTS at uniform rate (same for ALL lines = consistent voice).
    No per-line speed variation. Video slowdown handles remaining overflow."""
    target_duration = line.end_seconds - line.start_seconds
    start = line.start_seconds

    path, duration = get_or_synthesize(line.text, voice, UNIFORM_TTS_RATE, episode_id, line.index, db)

    overflow_ratio = (duration - target_duration) / target_duration if target_duration > 0 else 0.0

    return LineSyncResult(
        index=line.index,
        audio_path=path,
        actual_start=start,
        duration_seconds=duration,
        overflow_ratio=overflow_ratio,
    )


def calculate_video_speed_factor(sync_results: list[LineSyncResult], lines: list[SrtLine]) -> float:
    """Calculate uniform video speed factor so that most TTS lines fit naturally.

    Uses the 90th percentile of overflow ratios to avoid one extreme outlier
    slowing the entire video too much. Returns speed factor in [0.85, 1.0].
    Factor < 1.0 means video plays slower (more time for narration)."""
    overflow_ratios = sorted(
        [r.overflow_ratio for r in sync_results if r.overflow_ratio > 0.0], reverse=True
    )
    if not overflow_ratios:
        return 1.0

    # Use 90th percentile overflow to determine speed
    p90_idx = max(0, int(len(overflow_ratios) * 0.10))
    target_overflow = overflow_ratios[p90_idx]

    # speed_factor = 1 / (1 + overflow) -> video slows to accommodate
    speed_factor = 1.0 / (1.0 + target_overflow)
    speed_factor = max(1.0 - MAX_VIDEO_SLOWDOWN, speed_factor)

    return speed_factor
