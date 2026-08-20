from typing import Literal

from pydantic import BaseModel


class AutoPipelineConfig(BaseModel):
    voice: str = "sweet-female-vietnamese"
    tone: str = "neutral"
    translation_model: str = "qwen/qwen3.8-max"
    background_mode: Literal["keep_low", "mute", "vocal_remove"] = "vocal_remove"
    video_codec: str = "libx264"
    video_bitrate: str = "6M"
    audio_bitrate: str = "192k"


class AutoPipelineStart(BaseModel):
    source_url: str
    episode_number: int | None = None
    config: AutoPipelineConfig = AutoPipelineConfig()


class AutoPipelineStartResponse(BaseModel):
    episode_id: int
    job_id: int
