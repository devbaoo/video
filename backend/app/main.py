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

settings = get_settings()

app = FastAPI(title=settings.app_name)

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
