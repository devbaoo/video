from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.enums import JobStatus, JobType
from app.models.job import Job
from app.schemas.job import JobRead
from app.tasks.download_tasks import download_episode_task
from app.tasks.transcribe_tasks import transcribe_episode_task

router = APIRouter()

# Map job_type -> Celery task dùng cho retry. Các JobType khác (translate/...) sẽ được
# thêm vào map này khi task tương ứng được implement ở Phase sau.
JOB_TYPE_TASKS = {
    JobType.DOWNLOAD: download_episode_task,
    JobType.TRANSCRIBE: transcribe_episode_task,
}


@router.get("/jobs/{job_id}", response_model=JobRead)
def get_job(job_id: int, db: Session = Depends(get_db)) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job


@router.post("/jobs/{job_id}/retry", response_model=JobRead)
def retry_job(job_id: int, db: Session = Depends(get_db)) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    if job.status != JobStatus.FAILED:
        raise HTTPException(status_code=409, detail="job is not in FAILED status")

    task = JOB_TYPE_TASKS.get(job.job_type)
    if task is None:
        raise HTTPException(status_code=501, detail=f"retry not implemented for job_type={job.job_type}")

    job.status = JobStatus.PENDING
    job.progress_percent = 0.0
    job.error_message = None
    db.commit()
    db.refresh(job)

    async_result = task.delay(job.episode_id, job.id)
    job.celery_task_id = async_result.id
    db.commit()

    return job
