from sqlalchemy.orm import Session

from app.core.celery_app import celery_app
from app.services.transcribe_service import transcribe_episode
from app.tasks.safety import job_safe_task


@celery_app.task(bind=True, max_retries=0)
@job_safe_task
def transcribe_episode_task(self, episode_id: int, job_id: int, db: Session):
    transcribe_episode(episode_id, job_id, db)
