from fastapi import FastAPI

from app.api.episodes import router as episodes_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.projects import router as projects_router
from app.api.websocket import router as websocket_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(title=settings.app_name)

app.include_router(health_router)
app.include_router(projects_router)
app.include_router(episodes_router)
app.include_router(jobs_router)
app.include_router(websocket_router)
