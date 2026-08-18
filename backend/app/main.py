import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.blur_regions import router as blur_regions_router
from app.api.episodes import router as episodes_router
from app.api.export import router as export_router
from app.api.frames import router as frames_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.projects import router as projects_router
from app.api.subtitle_burn import router as subtitle_burn_router
from app.api.subtitles import router as subtitles_router
from app.api.translations import router as translations_router
from app.api.tts import router as tts_router
from app.api.videos import router as videos_router
from app.api.websocket import router as websocket_router
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models.base import utcnow
from app.models.job import Job, JobStatus

logger = logging.getLogger(__name__)
settings = get_settings()


def _recover_zombie_jobs() -> None:
    db = SessionLocal()
    try:
        stuck = db.query(Job).filter(Job.status == JobStatus.RUNNING).all()
        if stuck:
            logger.warning(f"Recovering {len(stuck)} zombie job(s) left RUNNING from previous process")
            for job in stuck:
                job.status = JobStatus.FAILED
                job.error_message = "Worker process died unexpectedly. Retry to continue."
                job.finished_at = utcnow()
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _recover_zombie_jobs()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(projects_router)
app.include_router(episodes_router)
app.include_router(jobs_router)
app.include_router(subtitles_router)
app.include_router(translations_router)
app.include_router(websocket_router)
app.include_router(blur_regions_router)
app.include_router(frames_router)
app.include_router(videos_router)
app.include_router(subtitle_burn_router)
app.include_router(tts_router)
app.include_router(export_router)
