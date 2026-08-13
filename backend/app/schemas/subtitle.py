from datetime import datetime

from pydantic import BaseModel

from app.models.enums import SubtitleLanguage, SubtitleSource


class SubtitleLineRead(BaseModel):
    index: int
    start_seconds: float
    end_seconds: float
    text: str


class SubtitleTrackRead(BaseModel):
    id: int
    episode_id: int
    language: SubtitleLanguage
    source: SubtitleSource
    file_path: str
    created_at: datetime
    lines: list[SubtitleLineRead]

    model_config = {"from_attributes": True}


class TranscribeResponse(BaseModel):
    job_id: int
