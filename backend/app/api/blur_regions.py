from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.blur_region import BlurRegion
from app.models.enums import JobStatus, JobType
from app.models.episode import Episode
from app.models.job import Job
from app.schemas.blur_region import BlurRegionCreate, BlurRegionRead, BlurRegionUpdate, BlurRenderResponse, Keyframe
from app.tasks.blur_tasks import render_blur_task

router = APIRouter()


def _get_episode_or_404(episode_id: int, db: Session) -> Episode:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")
    return episode


def _get_region_or_404(region_id: int, db: Session) -> BlurRegion:
    region = db.get(BlurRegion, region_id)
    if region is None:
        raise HTTPException(status_code=404, detail="blur region not found")
    return region


def _start_end_from_keyframes(keyframes: list[Keyframe]) -> tuple[float, float]:
    timestamps = [k.timestamp for k in keyframes]
    return min(timestamps), max(timestamps)


@router.post("/episodes/{episode_id}/blur-regions", response_model=BlurRegionRead)
def create_blur_region(episode_id: int, payload: BlurRegionCreate, db: Session = Depends(get_db)) -> BlurRegion:
    _get_episode_or_404(episode_id, db)

    start, end = _start_end_from_keyframes(payload.keyframes)
    region = BlurRegion(
        episode_id=episode_id,
        keyframes_json=[k.model_dump() for k in payload.keyframes],
        start_time_seconds=start,
        end_time_seconds=end,
    )
    db.add(region)
    db.commit()
    db.refresh(region)
    return region


@router.get("/episodes/{episode_id}/blur-regions", response_model=list[BlurRegionRead])
def list_blur_regions(episode_id: int, db: Session = Depends(get_db)) -> list[BlurRegion]:
    _get_episode_or_404(episode_id, db)
    return db.query(BlurRegion).filter(BlurRegion.episode_id == episode_id).order_by(BlurRegion.id).all()


@router.put("/blur-regions/{region_id}", response_model=BlurRegionRead)
def update_blur_region(region_id: int, payload: BlurRegionUpdate, db: Session = Depends(get_db)) -> BlurRegion:
    region = _get_region_or_404(region_id, db)

    start, end = _start_end_from_keyframes(payload.keyframes)
    region.keyframes_json = [k.model_dump() for k in payload.keyframes]
    region.start_time_seconds = start
    region.end_time_seconds = end
    db.commit()
    db.refresh(region)
    return region


@router.delete("/blur-regions/{region_id}", status_code=204)
def delete_blur_region(region_id: int, db: Session = Depends(get_db)) -> Response:
    region = _get_region_or_404(region_id, db)
    db.delete(region)
    db.commit()
    return Response(status_code=204)


@router.post("/episodes/{episode_id}/blur-regions/render", response_model=BlurRenderResponse)
def render_blur_regions(episode_id: int, db: Session = Depends(get_db)) -> BlurRenderResponse:
    _get_episode_or_404(episode_id, db)

    job = Job(episode_id=episode_id, job_type=JobType.BLUR_RENDER, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(job)

    async_result = render_blur_task.delay(episode_id, job.id)
    job.celery_task_id = async_result.id
    db.commit()

    return BlurRenderResponse(job_id=job.id)
