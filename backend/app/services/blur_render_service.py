import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.media_probe import probe_video_metadata
from app.core.storage import get_episode_dir
from app.models.asset_file import AssetFile
from app.models.base import utcnow
from app.models.blur_region import BlurRegion
from app.models.enums import AssetType, JobStatus
from app.models.job import Job
from app.video.blur_filter_builder import build_blur_filter_complex
from app.video.ffmpeg_runner import run_ffmpeg

logger = logging.getLogger(__name__)


def _get_raw_video_asset(db: Session, episode_id: int) -> AssetFile:
    asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.RAW_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    if asset is None:
        raise ValueError(f"no RAW_VIDEO asset found for episode {episode_id} — run download first")
    return asset


def _fail(job: Job, message: str) -> bool:
    job.status = JobStatus.FAILED
    job.error_message = message
    job.finished_at = utcnow()
    return False


def render_blur(episode_id: int, job_id: int, db: Session) -> bool:
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()

    try:
        raw_video = _get_raw_video_asset(db, episode_id)
    except ValueError as e:
        result = _fail(job, str(e))
        db.commit()
        return result

    duration = (raw_video.metadata_json or {}).get("duration_seconds")
    if duration is None:
        result = _fail(job, "raw video asset missing duration_seconds metadata")
        db.commit()
        return result

    regions = (
        db.query(BlurRegion).filter(BlurRegion.episode_id == episode_id).order_by(BlurRegion.id).all()
    )
    filter_complex = build_blur_filter_complex(regions)

    output_path = get_episode_dir(episode_id) / "blurred.mp4"
    if filter_complex:
        args = [
            "-i", raw_video.file_path,
            "-filter_complex", filter_complex,
            "-map", "[vout]",
            "-map", "0:a",
            "-c:a", "copy",
            str(output_path),
        ]
    else:
        args = ["-i", raw_video.file_path, "-c", "copy", str(output_path)]

    def on_progress(percent: float) -> None:
        job.progress_percent = percent
        db.commit()

    try:
        run_ffmpeg(args, float(duration), on_progress=on_progress)
    except RuntimeError as e:
        result = _fail(job, str(e))
        db.commit()
        return result

    metadata = probe_video_metadata(output_path)

    # Remove stale BURNED_VIDEO assets — they were built from an older blurred/raw video
    # and no longer reflect the current blur config. User must re-burn subtitle after blur.
    stale_burned = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.BURNED_VIDEO)
        .all()
    )
    for asset in stale_burned:
        Path(asset.file_path).unlink(missing_ok=True)
        db.delete(asset)

    db.add(
        AssetFile(
            episode_id=episode_id,
            asset_type=AssetType.BLURRED_VIDEO,
            file_path=str(output_path),
            metadata_json={
                "duration_seconds": metadata.duration_seconds,
                "width": metadata.width,
                "height": metadata.height,
                "codec": metadata.video_codec,
            },
        )
    )
    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    job.finished_at = utcnow()
    db.commit()
    logger.info(f"Episode {episode_id} blur-rendered, regions={len(regions)}")
    return True
