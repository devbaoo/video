from sqlalchemy.orm import Session

from app.core.celery_app import celery_app
from app.services.translate_service import translate_subtitle_track
from app.tasks.safety import job_safe_task


@celery_app.task(bind=True, max_retries=0)
@job_safe_task
def translate_subtitle_task(
    self, source_track_id: int, job_id: int, tone: str, model: str, target_language: str, db: Session
):
    translate_subtitle_track(source_track_id, tone, model, target_language, db, job_id)
