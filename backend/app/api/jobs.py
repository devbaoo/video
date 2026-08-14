from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.enums import JobStatus, JobType
from app.models.job import Job
from app.schemas.job import JobRead
from app.tasks.blur_tasks import render_blur_task
from app.tasks.download_tasks import download_episode_task
from app.tasks.transcribe_tasks import transcribe_episode_task

router = APIRouter()

# Map job_type -> Celery task dùng cho retry generic qua POST /jobs/{id}/retry. Chỉ áp dụng cho
# job type mà task chỉ cần (episode_id, job_id) để tự chạy lại từ đầu. TRANSLATE (Phase 3) KHÔNG
# nằm trong map này vì translate_subtitle_task cần thêm source_track_id/tone/model/target_language
# không tái tạo được chỉ từ episode_id+job_id (Job không lưu tham số riêng theo job_type) — job
# translate fail thì user bấm lại nút "Dịch" (POST /subtitles/{track_id}/translate) với cùng tham
# số, TranslationCache đã lưu các dòng dịch trước đó nên chỉ dịch phần còn thiếu (idempotent).
# BLUR_RENDER (Phase 4) đủ điều kiện nằm trong map này vì render_blur_task chỉ cần
# (episode_id, job_id) — regions đọc lại từ DB theo episode_id, không cần tham số riêng.
# SUBTITLE_BURN (Phase 5) KHÔNG nằm trong map này với lý do giống TRANSLATE:
# burn_subtitle_task cần thêm vi_track_id/style không tái tạo được chỉ từ episode_id+job_id —
# job fail thì user bấm lại nút "Burn" (POST /episodes/{id}/subtitle-burn) với style đang chọn.
JOB_TYPE_TASKS = {
    JobType.DOWNLOAD: download_episode_task,
    JobType.TRANSCRIBE: transcribe_episode_task,
    JobType.BLUR_RENDER: render_blur_task,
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
