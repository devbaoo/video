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
from app.models.enums import AssetType, JobStatus, SubtitleLanguage
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.stt.base import parse_srt_segments
from app.tts.audio_muxer import build_narration_track
from app.tts.sync_adjuster import LineSyncResult, sync_line

logger = logging.getLogger(__name__)


def _fail(job: Job, message: str) -> None:
    job.status = JobStatus.FAILED
    job.error_message = message
    job.finished_at = utcnow()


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
    """Sinh track thuyết minh độc lập `narration.wav` (AssetType.NARRATION_AUDIO) từ SRT Việt.

    Chỉ tạo track audio — việc ghép với video + xử lý audio nền là trách nhiệm Phase 7 (exporter),
    để `narration.wav` tái sử dụng độc lập (re-export nhiều config mà không chạy lại TTS tốn phí)."""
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
    if not lines:
        _fail(job, f"subtitle track {vi_track_id} has no lines")
        db.commit()
        return False

    sync_results: list[LineSyncResult | None] = [None] * len(lines)

    def _process_line(i: int) -> tuple[int, LineSyncResult]:
        """Run in a worker thread with its own DB session."""
        thread_db = SessionLocal()
        try:
            line = lines[i]
            next_line = lines[i + 1] if i + 1 < len(lines) else None
            return i, sync_line(line, next_line, voice, episode_id, thread_db)
        finally:
            thread_db.close()

    n_workers = min(get_settings().tts_parallel_workers, len(lines))
    try:
        with ThreadPoolExecutor(max_workers=n_workers) as executor:
            futures = {executor.submit(_process_line, i): i for i in range(len(lines))}
            for future in as_completed(futures):
                i, result = future.result()  # re-raises RuntimeError from worker
                sync_results[i] = result
                done = sum(1 for r in sync_results if r is not None)
                job.progress_percent = done / len(lines) * 90
                db.commit()
    except RuntimeError as e:
        _fail(job, str(e))
        db.commit()
        return False

    final_results: list[LineSyncResult] = [r for r in sync_results if r is not None]
    warnings = [r for r in final_results if r.sync_warning]
    total_duration = probe_video_metadata(raw_video_path).duration_seconds
    narration_path = build_narration_track(
        final_results, total_duration, get_episode_dir(episode_id) / "narration.wav"
    )

    db.add(
        AssetFile(
            episode_id=episode_id,
            asset_type=AssetType.NARRATION_AUDIO,
            file_path=str(narration_path),
            metadata_json={
                "voice": voice,
                "lines_count": len(final_results),
                "warnings_count": len(warnings),
                "warning_lines": [
                    {"index": r.index, "detail": r.warning_detail} for r in warnings
                ],
            },
        )
    )
    # warnings không phải lỗi cứng -> Job vẫn SUCCESS
    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    job.finished_at = utcnow()
    db.commit()
    logger.info(
        f"Episode {episode_id} narration generated from track {vi_track_id}, "
        f"lines={len(final_results)}, warnings={len(warnings)}"
    )
    return True
