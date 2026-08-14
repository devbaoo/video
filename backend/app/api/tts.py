from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.enums import JobStatus, JobType, SubtitleLanguage
from app.models.episode import Episode
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.schemas.tts import TtsGenerateRequest, TtsGenerateResponse, TtsPreviewRequest
from app.stt.base import parse_srt_segments
from app.tasks.tts_tasks import generate_narration_task
from app.tts.tts_cache_repo import get_or_synthesize

router = APIRouter()


def _get_vi_track_or_404(db: Session, episode_id: int, vi_track_id: int) -> SubtitleTrack:
    track = db.get(SubtitleTrack, vi_track_id)
    if track is None or track.episode_id != episode_id:
        raise HTTPException(status_code=404, detail="vi subtitle track not found for episode")
    if track.language != SubtitleLanguage.VI:
        raise HTTPException(status_code=400, detail="subtitle track is not a VI track")
    return track


@router.post("/episodes/{episode_id}/tts", response_model=TtsGenerateResponse)
def generate_tts(
    episode_id: int, payload: TtsGenerateRequest, db: Session = Depends(get_db)
) -> TtsGenerateResponse:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")
    _get_vi_track_or_404(db, episode_id, payload.vi_track_id)

    job = Job(episode_id=episode_id, job_type=JobType.TTS, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(job)

    async_result = generate_narration_task.delay(
        episode_id, payload.vi_track_id, payload.voice, job.id
    )
    job.celery_task_id = async_result.id
    db.commit()

    return TtsGenerateResponse(job_id=job.id)


@router.post("/episodes/{episode_id}/tts/preview")
def preview_tts_line(
    episode_id: int, payload: TtsPreviewRequest, db: Session = Depends(get_db)
) -> FileResponse:
    """Đồng bộ, nhanh: sinh 1 dòng qua get_or_synthesize(rate_percent=0), trả audio mp3. Không tạo Job."""
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    vi_track = (
        db.query(SubtitleTrack)
        .filter(
            SubtitleTrack.episode_id == episode_id,
            SubtitleTrack.language == SubtitleLanguage.VI,
        )
        .order_by(SubtitleTrack.id.desc())
        .first()
    )
    if vi_track is None:
        raise HTTPException(status_code=404, detail="no VI subtitle track found for episode")

    lines = parse_srt_segments(Path(vi_track.file_path).read_text(encoding="utf-8"))
    line = next((ln for ln in lines if ln.index == payload.line_index), None)
    if line is None:
        raise HTTPException(status_code=404, detail=f"line index {payload.line_index} not found")

    audio_path, _ = get_or_synthesize(line.text, payload.voice, 0, episode_id, line.index, db)
    return FileResponse(audio_path, media_type="audio/mpeg", filename=f"preview_line{line.index}.mp3")
