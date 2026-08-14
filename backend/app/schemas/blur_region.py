from datetime import datetime

from pydantic import BaseModel, Field


class Keyframe(BaseModel):
    timestamp: float
    x: float
    y: float
    w: float
    h: float


class BlurRegionCreate(BaseModel):
    keyframes: list[Keyframe] = Field(min_length=1)


class BlurRegionUpdate(BaseModel):
    keyframes: list[Keyframe] = Field(min_length=1)


class BlurRegionRead(BaseModel):
    id: int
    episode_id: int
    keyframes_json: list[Keyframe]
    start_time_seconds: float
    end_time_seconds: float
    created_at: datetime

    model_config = {"from_attributes": True}


class BlurRenderResponse(BaseModel):
    job_id: int
