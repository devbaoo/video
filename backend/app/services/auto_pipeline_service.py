import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.storage import get_episode_dir
from app.export.content_generator import generate_title_description
from app.export.exporter import export_final_video
from app.export.thumbnail_image_generator import generate_thumbnail_image
from app.export.thumbnail_prompt_generator import get_or_create_thumbnail_prompt
from app.models.asset_file import AssetFile
from app.models.base import utcnow
from app.models.enums import AssetType, JobStatus, JobType, SubtitleLanguage
from app.models.episode import Episode
from app.models.job import Job
from app.models.subtitle_track import SubtitleTrack
from app.schemas.auto_pipeline import AutoPipelineConfig
from app.schemas.export_config import ExportConfig
from app.services.download_service import download_episode
from app.services.transcribe_service import transcribe_episode
from app.services.translate_service import translate_subtitle_track
from app.services.tts_service import generate_narration
from app.translation.openrouter_client import get_openrouter_client

logger = logging.getLogger(__name__)


def _fail_main(main_job: Job, step: str, message: str, db: Session) -> None:
    main_job.status = JobStatus.FAILED
    main_job.error_message = f"[{step}] {message}"
    main_job.finished_at = utcnow()
    db.commit()


def _create_sub_job(episode_id: int, job_type: JobType, db: Session) -> Job:
    job = Job(episode_id=episode_id, job_type=job_type, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def _get_video_resolution(episode_id: int, db: Session) -> tuple[int, int]:
    """Get width x height of the raw video for this episode."""
    import subprocess
    import json as _json

    asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.RAW_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    if asset is None:
        return 1280, 720

    try:
        result = subprocess.run(
            [
                "ffprobe", "-v", "quiet", "-print_format", "json",
                "-show_streams", "-select_streams", "v:0", asset.file_path,
            ],
            capture_output=True, text=True, timeout=10,
        )
        info = _json.loads(result.stdout)
        stream = info["streams"][0]
        return int(stream["width"]), int(stream["height"])
    except Exception:
        return 1280, 720


def _generate_content_and_thumbnail(
    episode_id: int, config: AutoPipelineConfig, db: Session
) -> dict:
    """Generate title, description, and thumbnail image."""
    episode = db.get(Episode, episode_id)
    project = episode.project
    project_name = project.name if project else None
    series_name = project.series_name if project else None
    episode_number = episode.episode_number

    vi_track = (
        db.query(SubtitleTrack)
        .filter(SubtitleTrack.episode_id == episode_id, SubtitleTrack.language == SubtitleLanguage.VI)
        .order_by(SubtitleTrack.id.desc())
        .first()
    )
    if vi_track is None:
        raise RuntimeError("không tìm thấy subtitle VI để generate content")

    vi_srt_text = Path(vi_track.file_path).read_text(encoding="utf-8")
    client = get_openrouter_client()
    model = config.translation_model

    title, description = generate_title_description(
        vi_srt_text, "auto", model, client,
        project_name=project_name, series_name=series_name, episode_number=episode_number,
    )

    # Save title/description immediately so they persist even if thumbnail fails
    final_video_asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.FINAL_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    if final_video_asset:
        final_video_asset.metadata_json = {
            **(final_video_asset.metadata_json or {}),
            "title": title,
            "description": description,
        }
    db.commit()

    # Thumbnail generation is best-effort — failure does not affect title/description
    thumbnail_path = None
    try:
        thumbnail_prompt = get_or_create_thumbnail_prompt(
            episode_id, "auto", None, model, client, db
        )
        episode_dir = get_episode_dir(episode_id)
        width, height = _get_video_resolution(episode_id, db)
        thumbnail_bytes = generate_thumbnail_image(thumbnail_prompt, width=width, height=height)

        thumbnail_path = episode_dir / "thumbnail.png"
        thumbnail_path.write_bytes(thumbnail_bytes)

        db.add(AssetFile(
            episode_id=episode_id,
            asset_type=AssetType.THUMBNAIL_PROMPT,
            file_path=str(episode_dir / "thumbnail_prompt.txt"),
            metadata_json={"prompt": thumbnail_prompt},
        ))
        (episode_dir / "thumbnail_prompt.txt").write_text(thumbnail_prompt, encoding="utf-8")

        db.add(AssetFile(
            episode_id=episode_id,
            asset_type=AssetType.THUMBNAIL_IMAGE,
            file_path=str(thumbnail_path),
            metadata_json={"prompt": thumbnail_prompt, "width": width, "height": height},
        ))
        db.commit()
    except Exception as e:
        logger.warning(f"Thumbnail generation failed (non-fatal): {e}")

    return {"title": title, "description": description, "thumbnail_path": str(thumbnail_path) if thumbnail_path else None}


def _simple_export(episode_id: int, config: ExportConfig, job_id: int, db: Session) -> bool:
    job = db.get(Job, job_id)
    job.status = JobStatus.RUNNING
    job.started_at = utcnow()
    db.commit()
    try:
        final_path = export_final_video(episode_id, config, job_id, db)
    except RuntimeError as e:
        job.status = JobStatus.FAILED
        job.error_message = str(e)
        job.finished_at = utcnow()
        db.commit()
        return False
    db.add(AssetFile(episode_id=episode_id, asset_type=AssetType.FINAL_VIDEO, file_path=str(final_path)))
    job.status = JobStatus.SUCCESS
    job.progress_percent = 100.0
    job.finished_at = utcnow()
    db.commit()
    return True


def run_auto_pipeline(episode_id: int, config: AutoPipelineConfig, main_job_id: int, db: Session) -> bool:
    main_job = db.get(Job, main_job_id)
    main_job.status = JobStatus.RUNNING
    main_job.started_at = utcnow()
    db.commit()

    # Step 1: Download — skip if raw_video asset already exists (e.g. manually downloaded)
    existing_raw = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.RAW_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    if existing_raw is None:
        dl_job = _create_sub_job(episode_id, JobType.DOWNLOAD, db)
        outcome = download_episode(episode_id, dl_job.id, db)
        db.refresh(dl_job)
        if not outcome.success or dl_job.status != JobStatus.SUCCESS:
            _fail_main(main_job, "Download", dl_job.error_message or "download failed", db)
            return False
    main_job.progress_percent = 20.0
    db.commit()

    # Step 2: Transcribe (STT)
    tr_job = _create_sub_job(episode_id, JobType.TRANSCRIBE, db)
    transcribe_episode(episode_id, tr_job.id, db)
    db.refresh(tr_job)
    if tr_job.status != JobStatus.SUCCESS:
        _fail_main(main_job, "Transcribe", tr_job.error_message or "transcription failed", db)
        return False
    main_job.progress_percent = 40.0
    db.commit()

    # Step 3: Translate ZH -> VI
    zh_track = (
        db.query(SubtitleTrack)
        .filter(SubtitleTrack.episode_id == episode_id, SubtitleTrack.language == SubtitleLanguage.ZH)
        .order_by(SubtitleTrack.id.desc())
        .first()
    )
    if zh_track is None:
        _fail_main(main_job, "Translate", "không tìm thấy subtitle ZH sau khi transcribe", db)
        return False

    tl_job = _create_sub_job(episode_id, JobType.TRANSLATE, db)
    translate_subtitle_track(zh_track.id, config.tone, config.translation_model, "vi", db, tl_job.id)
    db.refresh(tl_job)
    if tl_job.status != JobStatus.SUCCESS:
        _fail_main(main_job, "Translate", tl_job.error_message or "translation failed", db)
        return False
    main_job.progress_percent = 60.0
    db.commit()

    # Step 6: TTS
    vi_track = (
        db.query(SubtitleTrack)
        .filter(SubtitleTrack.episode_id == episode_id, SubtitleTrack.language == SubtitleLanguage.VI)
        .order_by(SubtitleTrack.id.desc())
        .first()
    )
    if vi_track is None:
        _fail_main(main_job, "TTS", "không tìm thấy subtitle VI sau khi translate", db)
        return False

    tts_job = _create_sub_job(episode_id, JobType.TTS, db)
    generate_narration(episode_id, vi_track.id, config.voice, tts_job.id, db)
    db.refresh(tts_job)
    if tts_job.status != JobStatus.SUCCESS:
        _fail_main(main_job, "TTS", tts_job.error_message or "TTS failed", db)
        return False
    main_job.progress_percent = 80.0
    db.commit()

    # Step 7: Export (mux narration + video)
    export_config = ExportConfig(
        video_codec=config.video_codec,
        video_bitrate=config.video_bitrate,
        audio_bitrate=config.audio_bitrate,
        background_mode=config.background_mode,
        genre="auto",
        model=config.translation_model,
    )
    exp_job = _create_sub_job(episode_id, JobType.EXPORT, db)
    if not _simple_export(episode_id, export_config, exp_job.id, db):
        db.refresh(exp_job)
        _fail_main(main_job, "Export", exp_job.error_message or "export failed", db)
        return False
    main_job.progress_percent = 90.0
    db.commit()

    # Step 8: Content generation (title, description, thumbnail image)
    try:
        _generate_content_and_thumbnail(episode_id, config, db)
    except Exception as e:
        logger.warning(f"Content generation failed (non-fatal): {e}")

    main_job.status = JobStatus.SUCCESS
    main_job.progress_percent = 100.0
    main_job.finished_at = utcnow()
    episode = db.get(Episode, episode_id)
    if episode:
        episode.status = "ready"
    db.commit()
    logger.info(f"Auto pipeline for episode {episode_id} completed successfully")
    return True
