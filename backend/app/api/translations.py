from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.enums import JobStatus, JobType
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.schemas.subtitle import SubtitleLineRead
from app.schemas.translation import SubtitleLineUpdate, TranslateRequest, TranslateResponse
from app.stt.base import TranscriptionResult, parse_srt_segments
from app.tasks.translate_tasks import translate_subtitle_task

router = APIRouter()


def _get_track_or_404(track_id: int, db: Session) -> SubtitleTrack:
    track = db.get(SubtitleTrack, track_id)
    if track is None:
        raise HTTPException(status_code=404, detail="subtitle track not found")
    return track


@router.post("/subtitles/{track_id}/translate", response_model=TranslateResponse)
def translate_subtitle_endpoint(
    track_id: int, payload: TranslateRequest, db: Session = Depends(get_db)
) -> TranslateResponse:
    track = _get_track_or_404(track_id, db)

    job = Job(episode_id=track.episode_id, job_type=JobType.TRANSLATE, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(job)

    async_result = translate_subtitle_task.delay(
        track_id, job.id, payload.tone, payload.model, payload.target_language
    )
    job.celery_task_id = async_result.id
    db.commit()

    return TranslateResponse(job_id=job.id)


@router.get("/subtitles/{track_id}/lines", response_model=list[SubtitleLineRead])
def list_subtitle_lines(track_id: int, db: Session = Depends(get_db)) -> list[SubtitleLineRead]:
    track = _get_track_or_404(track_id, db)
    content = Path(track.file_path).read_text(encoding="utf-8")
    segments = parse_srt_segments(content)
    return [
        SubtitleLineRead(index=s.index, start_seconds=s.start_seconds, end_seconds=s.end_seconds, text=s.text)
        for s in segments
    ]


@router.patch("/subtitles/{track_id}/lines/{index}", response_model=SubtitleLineRead)
def update_subtitle_line(
    track_id: int, index: int, payload: SubtitleLineUpdate, db: Session = Depends(get_db)
) -> SubtitleLineRead:
    track = _get_track_or_404(track_id, db)
    content = Path(track.file_path).read_text(encoding="utf-8")
    segments = parse_srt_segments(content)

    target = next((s for s in segments if s.index == index), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"line {index} not found in track {track_id}")
    target.text = payload.text

    Path(track.file_path).write_text(
        TranscriptionResult(segments=segments, language=track.language.value).to_srt_string(),
        encoding="utf-8",
    )
    return SubtitleLineRead(
        index=target.index, start_seconds=target.start_seconds, end_seconds=target.end_seconds, text=target.text
    )
