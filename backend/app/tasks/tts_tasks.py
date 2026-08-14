from app.core.celery_app import celery_app
from app.core.db import SessionLocal
from app.services.tts_service import generate_narration


@celery_app.task(bind=True, max_retries=0)
def generate_narration_task(self, episode_id: int, vi_track_id: int, voice: str, job_id: int):
    db = SessionLocal()
    try:
        generate_narration(episode_id, vi_track_id, voice, job_id, db)
    finally:
        db.close()
