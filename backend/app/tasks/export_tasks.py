from app.core.celery_app import celery_app
from app.core.db import SessionLocal
from app.schemas.export_config import ExportConfig
from app.services.export_service import run_export


@celery_app.task(bind=True, max_retries=0)
def export_episode_task(self, episode_id: int, config: dict, job_id: int):
    db = SessionLocal()
    try:
        run_export(episode_id, ExportConfig(**config), job_id, db)
    finally:
        db.close()
