from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.asset_file import AssetFile
from app.models.enums import AssetType, JobStatus, JobType
from app.models.episode import Episode
from app.models.job import Job
from app.schemas.export_config import ExportConfig, ExportResponse, ExportResult
from app.tasks.export_tasks import export_episode_task

router = APIRouter()


def _get_latest_asset(db: Session, episode_id: int, asset_type: AssetType) -> AssetFile | None:
    return (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == asset_type)
        .order_by(AssetFile.id.desc())
        .first()
    )


@router.post("/episodes/{episode_id}/export", response_model=ExportResponse)
def export_episode(episode_id: int, payload: ExportConfig, db: Session = Depends(get_db)) -> ExportResponse:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    job = Job(episode_id=episode_id, job_type=JobType.EXPORT, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(job)

    async_result = export_episode_task.delay(episode_id, payload.model_dump(), job.id)
    job.celery_task_id = async_result.id
    db.commit()

    return ExportResponse(job_id=job.id)


@router.get("/episodes/{episode_id}/export-result", response_model=ExportResult)
def get_export_result(episode_id: int, db: Session = Depends(get_db)) -> ExportResult:
    final_video_asset = _get_latest_asset(db, episode_id, AssetType.FINAL_VIDEO)
    if final_video_asset is None:
        raise HTTPException(status_code=404, detail="no export result found for episode — run export first")

    thumbnail_asset = _get_latest_asset(db, episode_id, AssetType.THUMBNAIL_PROMPT)

    metadata = final_video_asset.metadata_json or {}
    return ExportResult(
        final_video_path=final_video_asset.file_path,
        title=metadata.get("title", ""),
        description=metadata.get("description", ""),
        thumbnail_prompt=(thumbnail_asset.metadata_json or {}).get("prompt", "") if thumbnail_asset else "",
    )


@router.get("/episodes/{episode_id}/final-video")
def get_final_video(episode_id: int, db: Session = Depends(get_db)) -> FileResponse:
    final_video_asset = _get_latest_asset(db, episode_id, AssetType.FINAL_VIDEO)
    if final_video_asset is None:
        raise HTTPException(status_code=404, detail="no FINAL_VIDEO asset found for episode — run export first")

    path = Path(final_video_asset.file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="final video file missing on disk")
    return FileResponse(path, media_type="video/mp4", filename="final_export.mp4")
