from app.core.celery_app import celery_app
from app.core.db import SessionLocal
from app.schemas.subtitle_style import SubtitleStyleConfig
from app.services.subtitle_burn_service import burn_subtitle


@celery_app.task(bind=True, max_retries=0)
def burn_subtitle_task(self, episode_id: int, vi_track_id: int, style: dict, job_id: int):
    db = SessionLocal()
    try:
        burn_subtitle(episode_id, vi_track_id, SubtitleStyleConfig(**style), job_id, db)
    finally:
        db.close()
