from typing import Literal

from pydantic import BaseModel


class ExportConfig(BaseModel):
    video_codec: str = "libx264"
    video_bitrate: str = "6M"
    audio_bitrate: str = "192k"
    resolution: str | None = None
    background_mode: Literal["keep_low", "mute", "vocal_remove"] = "vocal_remove"
    genre: str
    series_context: str | None = None
    model: str


class ExportResponse(BaseModel):
    job_id: int


class ExportResult(BaseModel):
    final_video_path: str
    title: str
    description: str
    thumbnail_prompt: str
    has_thumbnail_image: bool = False
