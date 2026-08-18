from sqlalchemy.orm import Session

from app.core.celery_app import celery_app
from app.schemas.subtitle_style import SubtitleStyleConfig
from app.services.subtitle_burn_service import burn_subtitle
from app.tasks.safety import job_safe_task


@celery_app.task(bind=True, max_retries=0)
@job_safe_task
def burn_subtitle_task(self, episode_id: int, vi_track_id: int, style: dict, job_id: int, db: Session):
    burn_subtitle(episode_id, vi_track_id, SubtitleStyleConfig(**style), job_id, db)
