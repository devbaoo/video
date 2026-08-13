from app.core.celery_app import celery_app
from app.core.db import SessionLocal
from app.services.translate_service import translate_subtitle_track


@celery_app.task(bind=True, max_retries=0)
def translate_subtitle_task(
    self, source_track_id: int, job_id: int, tone: str, model: str, target_language: str
):
    db = SessionLocal()
    try:
        translate_subtitle_track(source_track_id, tone, model, target_language, db, job_id)
    finally:
        db.close()
