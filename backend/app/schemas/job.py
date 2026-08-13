from pydantic import BaseModel

from app.models.enums import JobStatus, JobType


class JobRead(BaseModel):
    id: int
    job_type: JobType
    status: JobStatus
    progress_percent: float
    error_message: str | None

    model_config = {"from_attributes": True}
