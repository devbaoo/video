import logging
from dataclasses import dataclass
from typing import Callable

from sqlalchemy.orm import Session

from app.core.media_probe import VideoMetadata, probe_video_metadata
from app.core.storage import get_episode_dir
from app.downloaders.base import DownloadError, DownloadResult
from app.downloaders.factory import DownloaderFactory
from app.models.asset_file import AssetFile
from app.models.base import utcnow
from app.models.enums import AssetType, EpisodeStatus, JobStatus
from app.models.episode import Episode
from app.models.job import Job

logger = logging.getLogger(__name__)

ProgressPublisher = Callable[[int, float, str], None]


@dataclass
class DownloadOutcome:
    success: bool
    result: DownloadResult | None
    metadata: VideoMetadata | None
    errors: list[str]


def download_episode(
    episode_id: int,
    job_id: int,
    db: Session,
    progress_publisher: ProgressPublisher | None = None,
) -> DownloadOutcome:
    episode = db.get(Episode, episode_id)
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()

    dest_dir = get_episode_dir(episode_id)
    chain = DownloaderFactory.get_chain(episode.source_platform)
    errors: list[str] = []

    def on_progress(percent: float) -> None:
        job.progress_percent = percent
        db.commit()
        if progress_publisher:
            progress_publisher(job_id, percent, "running")

    for adapter in chain:
        try:
            result = adapter.download(episode.source_url, dest_dir, on_progress=on_progress)
            metadata = probe_video_metadata(result.file_path)

            db.add(AssetFile(
                episode_id=episode_id, asset_type=AssetType.RAW_VIDEO,
                file_path=str(result.file_path),
                metadata_json={
                    "duration_seconds": metadata.duration_seconds, "width": metadata.width,
                    "height": metadata.height, "codec": metadata.video_codec,
                    "adapter_used": adapter.name, "title": result.title,
                },
            ))
            episode.status = EpisodeStatus.READY
            job.status = JobStatus.SUCCESS
            job.progress_percent = 100.0
            job.finished_at = utcnow()
            db.commit()
            logger.info(f"Episode {episode_id} downloaded via adapter={adapter.name}")
            return DownloadOutcome(True, result, metadata, errors)
        except DownloadError as e:
            logger.warning(f"Episode {episode_id}: adapter {adapter.name} failed: {e.message}")
            errors.append(f"{adapter.name}: {e.message}")
            continue

    episode.status = EpisodeStatus.FAILED
    job.status = JobStatus.FAILED
    job.error_message = "; ".join(errors)
    job.finished_at = utcnow()
    db.commit()
    return DownloadOutcome(False, None, None, errors)
