from pydantic import BaseModel

from app.models.enums import AssetType, EpisodeStatus, SourcePlatform
from app.schemas.job import JobRead


class EpisodeCreate(BaseModel):
    source_url: str
    episode_number: int | None = None


class EpisodeCreateResponse(BaseModel):
    episode_id: int
    job_id: int


class AssetFileRead(BaseModel):
    id: int
    asset_type: AssetType
    file_path: str
    metadata_json: dict | None

    model_config = {"from_attributes": True}


class EpisodeRead(BaseModel):
    id: int
    project_id: int
    episode_number: int | None
    source_url: str
    source_platform: SourcePlatform
    status: EpisodeStatus
    asset_files: list[AssetFileRead]
    jobs: list[JobRead]

    model_config = {"from_attributes": True}
