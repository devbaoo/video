import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.media_probe import probe_video_metadata
from app.core.storage import get_episode_dir
from app.models.asset_file import AssetFile
from app.models.base import utcnow
from app.models.enums import AssetType, JobStatus, SubtitleLanguage
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.schemas.subtitle_style import SubtitleStyleConfig
from app.subtitle.ass_converter import SrtToAssConverter
from app.subtitle.path_escape import escape_ffmpeg_filter_path
from app.video.ffmpeg_runner import run_ffmpeg

logger = logging.getLogger(__name__)


_INPUT_VIDEO_PRIORITY = [AssetType.BLURRED_VIDEO, AssetType.RAW_VIDEO]


def _get_best_video_asset(db: Session, episode_id: int) -> AssetFile:
    for asset_type in _INPUT_VIDEO_PRIORITY:
        asset = (
            db.query(AssetFile)
            .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == asset_type)
            .order_by(AssetFile.id.desc())
            .first()
        )
        if asset and Path(asset.file_path).exists():
            return asset
    raise ValueError(f"no video asset found for episode {episode_id} — run download first")


def _get_vi_track(db: Session, episode_id: int, vi_track_id: int) -> SubtitleTrack:
    track = db.get(SubtitleTrack, vi_track_id)
    if track is None or track.episode_id != episode_id:
        raise ValueError(f"subtitle track {vi_track_id} not found for episode {episode_id}")
    if track.language != SubtitleLanguage.VI:
        raise ValueError(f"subtitle track {vi_track_id} is not a VI track (language={track.language})")
    return track


def _fail(job: Job, message: str) -> bool:
    job.status = JobStatus.FAILED
    job.error_message = message
    job.finished_at = utcnow()
    return False


def burn_subtitle(episode_id: int, vi_track_id: int, style: SubtitleStyleConfig, job_id: int, db: Session) -> bool:
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()

    try:
        video_asset = _get_best_video_asset(db, episode_id)
        track = _get_vi_track(db, episode_id, vi_track_id)
    except ValueError as e:
        result = _fail(job, str(e))
        db.commit()
        return result

    video_path = Path(video_asset.file_path)
    metadata = probe_video_metadata(video_path)
    logger.info(
        f"Episode {episode_id} burn-subtitle input: {video_asset.asset_type.value} ({video_path.name})"
    )

    ass_path, warnings = SrtToAssConverter().convert(
        Path(track.file_path), style, metadata.width, metadata.height
    )

    fonts_dir = escape_ffmpeg_filter_path(Path(get_settings().subtitle_fonts_dir))
    ass_escaped = escape_ffmpeg_filter_path(ass_path)
    out_path = get_episode_dir(episode_id) / "burned_video.mp4"

    def on_progress(percent: float) -> None:
        job.progress_percent = percent
        db.commit()

    try:
        run_ffmpeg(
            [
                "-i", str(video_path),
                "-vf", f"ass=filename='{ass_escaped}':fontsdir='{fonts_dir}'",
                "-c:a", "copy",
                str(out_path),
            ],
            total_duration_seconds=metadata.duration_seconds,
            on_progress=on_progress,
        )
    except RuntimeError as e:
        result = _fail(job, str(e))
        db.commit()
        return result

    db.add(
        AssetFile(
            episode_id=episode_id,
            asset_type=AssetType.BURNED_VIDEO,
            file_path=str(out_path),
            metadata_json={"style_warnings": warnings},
        )
    )
    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    job.finished_at = utcnow()
    db.commit()
    logger.info(f"Episode {episode_id} subtitle-burned, track={vi_track_id}, warnings={len(warnings)}")
    return True
