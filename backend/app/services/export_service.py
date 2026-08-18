import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.storage import get_episode_dir
from app.export.content_generator import generate_title_description
from app.export.exporter import export_final_video
from app.export.thumbnail_prompt_generator import get_or_create_thumbnail_prompt
from app.models.asset_file import AssetFile
from app.models.base import utcnow
from app.models.enums import AssetType, JobStatus, SubtitleLanguage
from app.models.episode import Episode
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.schemas.export_config import ExportConfig
from app.translation.openrouter_client import get_openrouter_client

logger = logging.getLogger(__name__)


def _fail(job: Job, message: str) -> None:
    job.status = JobStatus.FAILED
    job.error_message = message
    job.finished_at = utcnow()


def _get_latest_vi_track(db: Session, episode_id: int) -> SubtitleTrack | None:
    return (
        db.query(SubtitleTrack)
        .filter(SubtitleTrack.episode_id == episode_id, SubtitleTrack.language == SubtitleLanguage.VI)
        .order_by(SubtitleTrack.id.desc())
        .first()
    )


def run_export(episode_id: int, config: ExportConfig, job_id: int, db: Session) -> bool:
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()

    try:
        final_path = export_final_video(episode_id, config, job_id, db)
    except RuntimeError as e:
        _fail(job, str(e))
        db.commit()
        return False

    db.add(AssetFile(episode_id=episode_id, asset_type=AssetType.FINAL_VIDEO, file_path=str(final_path)))
    db.commit()

    vi_track = _get_latest_vi_track(db, episode_id)
    if vi_track is None:
        _fail(job, f"no VI subtitle track found for episode {episode_id} — cannot generate content")
        db.commit()
        return False

    episode = db.get(Episode, episode_id)
    project = episode.project
    project_name = project.name if project else None
    series_name = project.series_name if project else None
    episode_number = episode.episode_number

    try:
        vi_srt_text = Path(vi_track.file_path).read_text(encoding="utf-8")
        client = get_openrouter_client()
        title, description = generate_title_description(
            vi_srt_text, config.genre, config.model, client,
            project_name=project_name, series_name=series_name, episode_number=episode_number,
        )
        thumbnail_prompt = get_or_create_thumbnail_prompt(
            episode_id, config.genre, config.series_context, config.model, client, db
        )
    except Exception as e:
        _fail(job, f"content generation failed: {e}")
        db.commit()
        return False

    thumbnail_prompt_path = get_episode_dir(episode_id) / "thumbnail_prompt.txt"
    thumbnail_prompt_path.write_text(thumbnail_prompt, encoding="utf-8")
    db.add(
        AssetFile(
            episode_id=episode_id,
            asset_type=AssetType.THUMBNAIL_PROMPT,
            file_path=str(thumbnail_prompt_path),
            metadata_json={"prompt": thumbnail_prompt},
        )
    )

    final_video_asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.FINAL_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    final_video_asset.metadata_json = {
        **(final_video_asset.metadata_json or {}),
        "title": title,
        "description": description,
    }

    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    job.finished_at = utcnow()
    db.commit()
    logger.info(f"Episode {episode_id} export complete: final_video={final_path}")
    return True
