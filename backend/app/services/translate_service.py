import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.storage import get_episode_dir
from app.models.base import utcnow
from app.models.enums import JobStatus, SubtitleLanguage, SubtitleSource
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.stt.base import TranscriptionResult, TranscriptionSegment, parse_srt_segments
from app.translation.openrouter_client import get_openrouter_client
from app.translation.translator import SrtTranslator, TranslationError

logger = logging.getLogger(__name__)


def _fail(job: Job, message: str) -> None:
    job.status = JobStatus.FAILED
    job.error_message = message
    job.finished_at = utcnow()


def translate_subtitle_track(
    source_track_id: int, tone: str, model: str, target_language: str, db: Session, job_id: int
) -> SubtitleTrack | None:
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()

    source_track = db.get(SubtitleTrack, source_track_id)
    if source_track is None:
        _fail(job, f"source subtitle track {source_track_id} not found")
        db.commit()
        return None

    content = Path(source_track.file_path).read_text(encoding="utf-8")
    all_lines = parse_srt_segments(content)

    client = get_openrouter_client()
    translator = SrtTranslator(client, model, tone, target_language)
    try:
        translations = translator.translate_lines(all_lines, db)
    except TranslationError as e:
        _fail(job, str(e))
        db.commit()
        return None

    translated_segments = [
        TranscriptionSegment(
            index=line.index, start_seconds=line.start_seconds, end_seconds=line.end_seconds,
            text=translations[line.index],
        )
        for line in all_lines
    ]
    srt_text = TranscriptionResult(segments=translated_segments, language=target_language).to_srt_string()

    dest_path = get_episode_dir(source_track.episode_id) / f"subtitle_{target_language}_translated.srt"
    dest_path.write_text(srt_text, encoding="utf-8")

    track = SubtitleTrack(
        episode_id=source_track.episode_id,
        language=SubtitleLanguage(target_language),
        source=SubtitleSource.TRANSLATED,
        file_path=str(dest_path),
    )
    db.add(track)
    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    job.finished_at = utcnow()
    db.commit()
    db.refresh(track)
    logger.info(f"Subtitle track {source_track_id} translated -> track {track.id}")
    return track
