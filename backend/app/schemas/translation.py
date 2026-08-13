from pydantic import BaseModel


class TranslateRequest(BaseModel):
    tone: str = "neutral"
    model: str
    target_language: str = "vi"


class TranslateResponse(BaseModel):
    job_id: int


class SubtitleLineUpdate(BaseModel):
    text: str
