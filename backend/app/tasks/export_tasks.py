from sqlalchemy.orm import Session

from app.core.celery_app import celery_app
from app.schemas.export_config import ExportConfig
from app.services.export_service import run_export
from app.tasks.safety import job_safe_task


@celery_app.task(bind=True, max_retries=0)
@job_safe_task
def export_episode_task(self, episode_id: int, config: dict, job_id: int, db: Session):
    run_export(episode_id, ExportConfig(**config), job_id, db)
