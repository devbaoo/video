from app.core.celery_app import celery_app
from app.core.db import SessionLocal
from app.services.transcribe_service import transcribe_episode


@celery_app.task(bind=True, max_retries=0)
def transcribe_episode_task(self, episode_id: int, job_id: int):
    db = SessionLocal()
    try:
        transcribe_episode(episode_id, job_id, db)
    finally:
        db.close()
