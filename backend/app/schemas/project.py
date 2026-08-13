from pydantic import BaseModel


class ProjectCreate(BaseModel):
    name: str
    series_name: str | None = None


class ProjectRead(BaseModel):
    id: int
    name: str
    series_name: str | None

    model_config = {"from_attributes": True}
