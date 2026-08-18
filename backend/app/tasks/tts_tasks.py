from sqlalchemy.orm import Session

from app.core.celery_app import celery_app
from app.services.tts_service import generate_narration
from app.tasks.safety import job_safe_task


@celery_app.task(bind=True, max_retries=0)
@job_safe_task
def generate_narration_task(self, episode_id: int, vi_track_id: int, voice: str, job_id: int, db: Session):
    generate_narration(episode_id, vi_track_id, voice, job_id, db)
