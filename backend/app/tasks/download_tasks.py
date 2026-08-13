from app.core.celery_app import celery_app
from app.core.db import SessionLocal
from app.services.download_service import download_episode


@celery_app.task(bind=True, max_retries=0)
def download_episode_task(self, episode_id: int, job_id: int):
    db = SessionLocal()
    try:
        download_episode(episode_id, job_id, db)
    finally:
        db.close()
