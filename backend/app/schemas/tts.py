from pydantic import BaseModel


class TtsGenerateRequest(BaseModel):
    vi_track_id: int
    voice: str


class TtsGenerateResponse(BaseModel):
    job_id: int


class TtsPreviewRequest(BaseModel):
    line_index: int
    voice: str
