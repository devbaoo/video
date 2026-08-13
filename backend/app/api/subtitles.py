from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.enums import JobStatus, JobType
from app.models.episode import Episode
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.schemas.subtitle import SubtitleLineRead, SubtitleTrackRead, TranscribeResponse
from app.services.transcribe_service import import_subtitle
from app.stt.base import parse_srt_segments
from app.tasks.transcribe_tasks import transcribe_episode_task

router = APIRouter()


def _to_subtitle_track_read(track: SubtitleTrack) -> SubtitleTrackRead:
    content = Path(track.file_path).read_text(encoding="utf-8")
    segments = parse_srt_segments(content)
    return SubtitleTrackRead(
        id=track.id,
        episode_id=track.episode_id,
        language=track.language,
        source=track.source,
        file_path=track.file_path,
        created_at=track.created_at,
        lines=[
            SubtitleLineRead(
                index=s.index, start_seconds=s.start_seconds, end_seconds=s.end_seconds, text=s.text
            )
            for s in segments
        ],
    )


@router.post("/episodes/{episode_id}/subtitles/transcribe", response_model=TranscribeResponse)
def transcribe_episode_endpoint(episode_id: int, db: Session = Depends(get_db)) -> TranscribeResponse:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    job = Job(episode_id=episode_id, job_type=JobType.TRANSCRIBE, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(job)

    async_result = transcribe_episode_task.delay(episode_id, job.id)
    job.celery_task_id = async_result.id
    db.commit()

    return TranscribeResponse(job_id=job.id)


@router.post("/episodes/{episode_id}/subtitles/import", response_model=SubtitleTrackRead)
async def import_subtitle_endpoint(
    episode_id: int, file: UploadFile, db: Session = Depends(get_db)
) -> SubtitleTrackRead:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    content = await file.read()
    try:
        track = import_subtitle(episode_id, content, db)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return _to_subtitle_track_read(track)


@router.get("/episodes/{episode_id}/subtitles", response_model=list[SubtitleTrackRead])
def list_subtitles(episode_id: int, db: Session = Depends(get_db)) -> list[SubtitleTrackRead]:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    tracks = (
        db.query(SubtitleTrack)
        .filter(SubtitleTrack.episode_id == episode_id)
        .order_by(SubtitleTrack.id)
        .all()
    )
    return [_to_subtitle_track_read(t) for t in tracks]
