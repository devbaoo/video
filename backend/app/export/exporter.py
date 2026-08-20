from pathlib import Path

from sqlalchemy.orm import Session

from app.core.media_probe import probe_video_metadata
from app.core.storage import get_episode_dir
from app.models.asset_file import AssetFile
from app.models.enums import AssetType
from app.models.job import Job
from app.schemas.export_config import ExportConfig
from app.tts.audio_muxer import mix_with_background
from app.video.ffmpeg_runner import run_ffmpeg

_VIDEO_PRIORITY = [AssetType.BURNED_VIDEO, AssetType.BLURRED_VIDEO, AssetType.RAW_VIDEO]

_SHORTHAND_MAP = {"1080p": "-2:1080", "720p": "-2:720", "480p": "-2:480", "360p": "-2:360"}


def _resolve_scale_value(resolution: str) -> str:
    if resolution in _SHORTHAND_MAP:
        return _SHORTHAND_MAP[resolution]
    if "x" in resolution:
        return resolution.replace("x", ":")
    return resolution


def pick_best_video_asset(db: Session, episode_id: int) -> AssetFile:
    for asset_type in _VIDEO_PRIORITY:
        asset = (
            db.query(AssetFile)
            .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == asset_type)
            .order_by(AssetFile.id.desc())
            .first()
        )
        if asset and Path(asset.file_path).exists():
            return asset
    raise RuntimeError(f"Episode {episode_id}: không có video asset nào (raw/blurred/burned)")


def _update_job_progress(db: Session, job_id: int, percent: float) -> None:
    job = db.get(Job, job_id)
    job.progress_percent = percent
    db.commit()


def export_final_video(episode_id: int, config: ExportConfig, job_id: int, db: Session) -> Path:
    video_asset = pick_best_video_asset(db, episode_id)
    narration_asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.NARRATION_AUDIO)
        .order_by(AssetFile.id.desc())
        .first()
    )

    # Read video_speed_factor from narration metadata
    video_speed_factor = 1.0
    if narration_asset and narration_asset.metadata_json:
        video_speed_factor = narration_asset.metadata_json.get("video_speed_factor", 1.0)

    work_dir = get_episode_dir(episode_id)
    if narration_asset:
        muxed_path = work_dir / "muxed_pre_encode.mp4"
        mix_with_background(
            Path(video_asset.file_path),
            Path(narration_asset.file_path),
            config.background_mode,
            muxed_path,
            video_speed_factor=video_speed_factor,
        )
    else:
        muxed_path = Path(video_asset.file_path)

    final_path = work_dir / "final_export.mp4"
    needs_reencode = narration_asset is not None or config.resolution is not None
    if needs_reencode:
        args = [
            "-i", str(muxed_path),
            "-c:v", config.video_codec, "-b:v", config.video_bitrate,
            "-c:a", "aac", "-b:a", config.audio_bitrate,
        ]
        if config.resolution:
            scale_value = _resolve_scale_value(config.resolution)
            args += ["-vf", f"scale={scale_value}"]
    else:
        args = ["-i", str(muxed_path), "-c", "copy"]
    args += [str(final_path)]

    duration = probe_video_metadata(Path(video_asset.file_path)).duration_seconds
    final_duration = duration / video_speed_factor
    run_ffmpeg(args, total_duration_seconds=final_duration, on_progress=lambda p: _update_job_progress(db, job_id, p))
    return final_path
