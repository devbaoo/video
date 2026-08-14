from app.core.celery_app import celery_app
from app.core.db import SessionLocal
from app.services.blur_render_service import render_blur


@celery_app.task(bind=True, max_retries=0)
def render_blur_task(self, episode_id: int, job_id: int):
    db = SessionLocal()
    try:
        render_blur(episode_id, job_id, db)
    finally:
        db.close()
