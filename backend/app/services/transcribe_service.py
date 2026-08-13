import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.audio_extract import extract_audio
from app.core.storage import get_episode_dir
from app.models.asset_file import AssetFile
from app.models.base import utcnow
from app.models.enums import AssetType, JobStatus, SubtitleLanguage, SubtitleSource
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.stt.base import Transcriber, TranscriptionError, parse_srt_segments
from app.stt.buzz_transcriber import BuzzTranscriber
from app.stt.device import detect_device
from app.stt.faster_whisper_transcriber import FasterWhisperTranscriber
from app.stt.whisper_cpp_transcriber import WhisperCppTranscriber

logger = logging.getLogger(__name__)

CUDA_ERROR_MARKERS = ("cuda", "cudnn")


def _get_raw_video_asset(db: Session, episode_id: int) -> AssetFile:
    asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.RAW_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    if asset is None:
        raise ValueError(f"no RAW_VIDEO asset found for episode {episode_id} — run download first")
    return asset


def _pick_transcriber() -> Transcriber:
    from app.core.config import get_settings

    settings = get_settings()
    if settings.stt_engine == "whisper_cpp":
        return WhisperCppTranscriber()
    elif settings.stt_engine == "buzz":
        return BuzzTranscriber()
    return FasterWhisperTranscriber()


def _is_cuda_error(message: str) -> bool:
    lowered = message.lower()
    return any(marker in lowered for marker in CUDA_ERROR_MARKERS)


def _validate_srt_file(path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    try:
        segments = parse_srt_segments(content)
    except Exception as e:
        raise ValueError(f"generated .srt failed to parse: {e}") from e

    for i in range(len(segments) - 1):
        if segments[i].end_seconds > segments[i + 1].start_seconds:
            raise ValueError(
                f"overlapping segments: segment {segments[i].index} "
                f"(ends {segments[i].end_seconds}s) overlaps segment {segments[i + 1].index} "
                f"(starts {segments[i + 1].start_seconds}s)"
            )


def _fail(job: Job, message: str) -> bool:
    job.status = JobStatus.FAILED
    job.error_message = message
    job.finished_at = utcnow()
    return False


def transcribe_episode(episode_id: int, job_id: int, db: Session) -> bool:
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()

    try:
        raw_video = _get_raw_video_asset(db, episode_id)
    except ValueError as e:
        result = _fail(job, str(e))
        db.commit()
        return result

    wav_path = get_episode_dir(episode_id) / "audio_zh.wav"
    try:
        extract_audio(Path(raw_video.file_path), wav_path)
    except RuntimeError as e:
        result = _fail(job, str(e))
        db.commit()
        return result

    engine = _pick_transcriber()
    try:
        transcription = engine.transcribe(wav_path, language="zh")
    except TranscriptionError as e:
        if isinstance(engine, FasterWhisperTranscriber) and _is_cuda_error(str(e)):
            device, _ = detect_device()
            if device == "cuda":
                logger.warning(f"Episode {episode_id}: faster-whisper CUDA failed ({e}); retrying on CPU")
                fallback_engine = FasterWhisperTranscriber(device="cpu", compute_type="int8")
                try:
                    transcription = fallback_engine.transcribe(wav_path, language="zh")
                except TranscriptionError as e2:
                    result = _fail(job, str(e2))
                    db.commit()
                    return result
            else:
                result = _fail(job, str(e))
                db.commit()
                return result
        else:
            result = _fail(job, str(e))
            db.commit()
            return result

    srt_path = get_episode_dir(episode_id) / "subtitle_zh_asr.srt"
    srt_path.write_text(transcription.to_srt_string(), encoding="utf-8")
    try:
        _validate_srt_file(srt_path)
    except ValueError as e:
        result = _fail(job, str(e))
        db.commit()
        return result

    db.add(
        SubtitleTrack(
            episode_id=episode_id,
            language=SubtitleLanguage.ZH,
            source=SubtitleSource.ASR,
            file_path=str(srt_path),
        )
    )
    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    job.finished_at = utcnow()
    db.commit()
    logger.info(f"Episode {episode_id} transcribed via engine={engine.name}")
    return True


def import_subtitle(episode_id: int, uploaded_content: bytes, db: Session) -> SubtitleTrack:
    try:
        text = uploaded_content.decode("utf-8")
        parse_srt_segments(text)
    except Exception as e:
        raise ValueError(f"invalid .srt content: {e}") from e

    srt_path = get_episode_dir(episode_id) / "subtitle_zh_import.srt"
    srt_path.write_text(text, encoding="utf-8")

    track = SubtitleTrack(
        episode_id=episode_id,
        language=SubtitleLanguage.ZH,
        source=SubtitleSource.IMPORT,
        file_path=str(srt_path),
    )
    db.add(track)
    db.commit()
    db.refresh(track)
    return track
