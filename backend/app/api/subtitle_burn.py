from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.enums import JobStatus, JobType
from app.models.episode import Episode
from app.models.job import Job
from app.schemas.subtitle_style import SubtitleBurnRequest, SubtitleBurnResponse
from app.tasks.subtitle_burn_tasks import burn_subtitle_task

router = APIRouter()


@router.post("/episodes/{episode_id}/subtitle-burn", response_model=SubtitleBurnResponse)
def burn_subtitle(episode_id: int, payload: SubtitleBurnRequest, db: Session = Depends(get_db)) -> SubtitleBurnResponse:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    job = Job(episode_id=episode_id, job_type=JobType.SUBTITLE_BURN, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(job)

    async_result = burn_subtitle_task.delay(episode_id, payload.vi_track_id, payload.style.model_dump(), job.id)
    job.celery_task_id = async_result.id
    db.commit()

    return SubtitleBurnResponse(job_id=job.id)
