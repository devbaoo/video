from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "video_localization",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.tasks.download_tasks",
        "app.tasks.transcribe_tasks",
        "app.tasks.translate_tasks",
        "app.tasks.blur_tasks",
        "app.tasks.subtitle_burn_tasks",
        "app.tasks.tts_tasks",
        "app.tasks.export_tasks",
        "app.tasks.auto_pipeline_task",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
)
