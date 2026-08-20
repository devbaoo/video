from sqlalchemy.orm import Session

from app.core.celery_app import celery_app
from app.tasks.safety import job_safe_task


@celery_app.task(bind=True, max_retries=0)
@job_safe_task
def auto_pipeline_task(self, episode_id: int, config: dict, job_id: int, db: Session):
    from app.schemas.auto_pipeline import AutoPipelineConfig
    from app.services.auto_pipeline_service import run_auto_pipeline

    run_auto_pipeline(episode_id, AutoPipelineConfig(**config), job_id, db)
