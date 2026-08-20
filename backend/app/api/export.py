from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.asset_file import AssetFile
from app.models.blur_region import BlurRegion
from app.models.enums import AssetType, JobStatus, JobType, SubtitleLanguage
from app.models.episode import Episode
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.schemas.export_config import ExportConfig, ExportResponse, ExportResult
from app.tasks.export_tasks import export_episode_task


def _get_latest_vi_track(db: Session, episode_id: int) -> SubtitleTrack | None:
    return (
        db.query(SubtitleTrack)
        .filter(SubtitleTrack.episode_id == episode_id, SubtitleTrack.language == SubtitleLanguage.VI)
        .order_by(SubtitleTrack.id.desc())
        .first()
    )

router = APIRouter()


def _get_latest_asset(db: Session, episode_id: int, asset_type: AssetType) -> AssetFile | None:
    return (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == asset_type)
        .order_by(AssetFile.id.desc())
        .first()
    )


def _check_export_prerequisites(db: Session, episode_id: int) -> list[str]:
    """Return list of missing prerequisite warnings."""
    warnings = []

    has_blur_regions = db.query(BlurRegion).filter(BlurRegion.episode_id == episode_id).first() is not None
    has_blurred_video = _get_latest_asset(db, episode_id, AssetType.BLURRED_VIDEO) is not None
    if has_blur_regions and not has_blurred_video:
        warnings.append("Có vùng blur đã cấu hình nhưng chưa render — chạy Render Blur trước khi export")

    has_vi_track = (
        db.query(SubtitleTrack)
        .filter(SubtitleTrack.episode_id == episode_id, SubtitleTrack.language == SubtitleLanguage.VI)
        .first()
        is not None
    )

    has_narration = _get_latest_asset(db, episode_id, AssetType.NARRATION_AUDIO) is not None
    if has_vi_track and not has_narration:
        warnings.append("Có subtitle VI nhưng chưa tạo thuyết minh TTS — chạy TTS trước khi export")

    return warnings


@router.post("/episodes/{episode_id}/export", response_model=ExportResponse)
def export_episode(episode_id: int, payload: ExportConfig, db: Session = Depends(get_db)) -> ExportResponse:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    missing = _check_export_prerequisites(db, episode_id)
    if missing:
        raise HTTPException(status_code=409, detail={"missing_prerequisites": missing})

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

    thumbnail_prompt_asset = _get_latest_asset(db, episode_id, AssetType.THUMBNAIL_PROMPT)
    thumbnail_image_asset = _get_latest_asset(db, episode_id, AssetType.THUMBNAIL_IMAGE)

    metadata = final_video_asset.metadata_json or {}
    return ExportResult(
        final_video_path=final_video_asset.file_path,
        title=metadata.get("title", ""),
        description=metadata.get("description", ""),
        thumbnail_prompt=(thumbnail_prompt_asset.metadata_json or {}).get("prompt", "") if thumbnail_prompt_asset else "",
        has_thumbnail_image=thumbnail_image_asset is not None,
    )


@router.get("/episodes/{episode_id}/vi-srt")
def get_vi_srt(episode_id: int, db: Session = Depends(get_db)) -> FileResponse:
    track = _get_latest_vi_track(db, episode_id)
    if track is None:
        raise HTTPException(status_code=404, detail="no VI subtitle track found for episode")
    path = Path(track.file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="VI SRT file missing on disk")
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename="subtitle_vi.srt")


@router.get("/episodes/{episode_id}/final-video")
def get_final_video(episode_id: int, db: Session = Depends(get_db)) -> FileResponse:
    final_video_asset = _get_latest_asset(db, episode_id, AssetType.FINAL_VIDEO)
    if final_video_asset is None:
        raise HTTPException(status_code=404, detail="no FINAL_VIDEO asset found for episode — run export first")

    path = Path(final_video_asset.file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="final video file missing on disk")
    return FileResponse(path, media_type="video/mp4", filename="final_export.mp4")


@router.get("/episodes/{episode_id}/thumbnail")
def get_thumbnail(episode_id: int, db: Session = Depends(get_db)) -> FileResponse:
    asset = _get_latest_asset(db, episode_id, AssetType.THUMBNAIL_IMAGE)
    if asset is None:
        raise HTTPException(status_code=404, detail="no thumbnail image found for episode")

    path = Path(asset.file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="thumbnail image file missing on disk")
    return FileResponse(path, media_type="image/png", filename="thumbnail.png")
