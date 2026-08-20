import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.media_probe import probe_video_metadata
from app.core.storage import get_episode_dir
from app.models.asset_file import AssetFile
from app.models.base import utcnow
from app.models.enums import AssetType, JobStatus, SubtitleLanguage, SubtitleSource
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.stt.base import parse_srt_segments
from app.tts.audio_muxer import build_narration_track, resolve_collisions
from app.tts.sync_adjuster import (
    CONDENSE_THRESHOLD,
    LineSyncResult,
    calculate_video_speed_factor,
    sync_line,
)

logger = logging.getLogger(__name__)


def _fail(job: Job, message: str) -> None:
    job.status = JobStatus.FAILED
    job.error_message = message
    job.finished_at = utcnow()


def _seconds_to_srt_ts(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds % 1) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _build_synced_srt(
    sync_results: list[LineSyncResult], lines: list, speed_factor: float
) -> str:
    """Build SRT with timestamps adjusted for video speed factor.

    LineSyncResult.index is 1-based (from SRT sequence numbers).
    lines is 0-based, so use r.index - 1 to get correct text.
    SRT end times are capped at the next entry's start to prevent overlapping
    entries in video editors (audio may still overlap slightly for naturalness).
    """
    ordered = sorted(sync_results, key=lambda r: r.index)
    # Pre-compute all adjusted starts
    adjusted_starts = [r.actual_start / speed_factor for r in ordered]
    parts = []
    for seq, (r, adj_start) in enumerate(zip(ordered, adjusted_starts), start=1):
        line_idx = r.index - 1
        text = lines[line_idx].text if 0 <= line_idx < len(lines) else ""
        adj_end = adj_start + r.duration_seconds
        # Cap end at next entry's start minus 50ms gap (2 frames at 25fps)
        # to prevent overlap in video editors which work in frames, not ms
        if seq < len(ordered):
            next_start = adjusted_starts[seq]  # seq is 1-based, so this is index seq
            adj_end = min(adj_end, next_start - 0.100)
        start_ts = _seconds_to_srt_ts(adj_start)
        end_ts = _seconds_to_srt_ts(max(adj_start + 0.1, adj_end))
        parts.append(f"{seq}\n{start_ts} --> {end_ts}\n{text}")
    return "\n\n".join(parts) + "\n"


def _get_raw_video_path(db: Session, episode_id: int) -> Path:
    asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.RAW_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    if asset is None:
        raise ValueError(f"no RAW_VIDEO asset found for episode {episode_id} — run download first")
    return Path(asset.file_path)


def _get_vi_track(db: Session, episode_id: int, vi_track_id: int) -> SubtitleTrack:
    track = db.get(SubtitleTrack, vi_track_id)
    if track is None or track.episode_id != episode_id:
        raise ValueError(f"subtitle track {vi_track_id} not found for episode {episode_id}")
    if track.language != SubtitleLanguage.VI:
        raise ValueError(f"subtitle track {vi_track_id} is not a VI track (language={track.language})")
    return track


def generate_narration(
    episode_id: int, vi_track_id: int, voice: str, job_id: int, db: Session
) -> bool:
    """Generate narration track from Vietnamese SRT.

    All TTS is at rate=0 (natural speed, consistent voice quality).
    Overflowing lines are handled by text condensing + video slowdown (calculated here,
    applied at export stage)."""
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()

    try:
        track = _get_vi_track(db, episode_id, vi_track_id)
        raw_video_path = _get_raw_video_path(db, episode_id)
    except ValueError as e:
        _fail(job, str(e))
        db.commit()
        return False

    lines = parse_srt_segments(Path(track.file_path).read_text(encoding="utf-8"))
    lines = [l for l in lines if l.text.strip()]
    if not lines:
        _fail(job, f"subtitle track {vi_track_id} has no lines")
        db.commit()
        return False

    sync_results: list[LineSyncResult | None] = [None] * len(lines)

    def _process_line(i: int, lines_list: list) -> tuple[int, LineSyncResult]:
        thread_db = SessionLocal()
        try:
            line = lines_list[i]
            next_line = lines_list[i + 1] if i + 1 < len(lines_list) else None
            return i, sync_line(line, next_line, voice, episode_id, thread_db)
        finally:
            thread_db.close()

    n_workers = min(get_settings().tts_parallel_workers, len(lines))

    # === Pass 1: TTS all lines at rate=0 (natural, consistent voice) ===
    try:
        with ThreadPoolExecutor(max_workers=n_workers) as executor:
            futures = {executor.submit(_process_line, i, lines): i for i in range(len(lines))}
            for future in as_completed(futures):
                i, result = future.result()
                sync_results[i] = result
                done = sum(1 for r in sync_results if r is not None)
                job.progress_percent = done / len(lines) * 60
                db.commit()
    except RuntimeError as e:
        _fail(job, str(e))
        db.commit()
        return False

    # === Calculate video speed factor ===
    first_pass_results = [r for r in sync_results if r is not None]
    speed_factor = calculate_video_speed_factor(first_pass_results, lines)
    logger.info(f"Episode {episode_id}: video speed factor = {speed_factor:.3f}")

    # === Skip condensing — video slowdown + uniform rate handles timing ===
    overflow_lines = []
    for i, r in enumerate(sync_results):
        if r is None:
            continue
        target_dur = lines[i].end_seconds - lines[i].start_seconds
        if target_dur <= 0:
            continue
        adjusted_target = target_dur / speed_factor
        overflow_after_slowdown = (r.duration_seconds - adjusted_target) / adjusted_target
        if overflow_after_slowdown > CONDENSE_THRESHOLD:
            overflow_lines.append(i)

    if overflow_lines:
        logger.info(
            f"Episode {episode_id}: {len(overflow_lines)} lines still overflow > "
            f"{CONDENSE_THRESHOLD*100:.0f}% after video slowdown (accepted, no condensing)"
        )

    # === Build narration track ===
    final_results: list[LineSyncResult] = [r for r in sync_results if r is not None]
    final_results = resolve_collisions(final_results, speed_factor)
    total_duration = probe_video_metadata(raw_video_path).duration_seconds
    narration_path = build_narration_track(
        final_results, total_duration, get_episode_dir(episode_id) / "narration.wav",
        speed_factor=speed_factor,
    )

    overflow_count = sum(1 for r in final_results if r.overflow_ratio > 0.05)
    db.add(
        AssetFile(
            episode_id=episode_id,
            asset_type=AssetType.NARRATION_AUDIO,
            file_path=str(narration_path),
            metadata_json={
                "voice": voice,
                "lines_count": len(final_results),
                "overflow_count": overflow_count,
                "video_speed_factor": speed_factor,
            },
        )
    )

    synced_srt_text = _build_synced_srt(final_results, lines, speed_factor)
    synced_srt_path = get_episode_dir(episode_id) / "subtitle_vi_synced.srt"
    synced_srt_path.write_text(synced_srt_text, encoding="utf-8")
    db.add(
        SubtitleTrack(
            episode_id=episode_id,
            language=SubtitleLanguage.VI,
            source=SubtitleSource.TTS_SYNCED,
            file_path=str(synced_srt_path),
        )
    )

    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    job.finished_at = utcnow()
    db.commit()
    logger.info(
        f"Episode {episode_id} narration done: lines={len(final_results)}, "
        f"overflow={overflow_count}, speed_factor={speed_factor:.3f}"
    )
    return True
