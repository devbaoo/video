from sqlalchemy.orm import Session

from app.core.celery_app import celery_app
from app.services.blur_render_service import render_blur
from app.tasks.safety import job_safe_task


@celery_app.task(bind=True, max_retries=0)
@job_safe_task
def render_blur_task(self, episode_id: int, job_id: int, db: Session):
    render_blur(episode_id, job_id, db)
