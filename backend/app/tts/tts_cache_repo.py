import hashlib
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.audio_probe import probe_audio_duration
from app.core.storage import get_episode_dir
from app.models.tts_cache import TtsCache
from app.tts.edge_tts_synthesizer import EdgeTtsSynthesizer


def _content_hash(text: str, voice: str, rate_percent: int) -> str:
    return hashlib.sha256(f"{text}|{voice}|{rate_percent}".encode()).hexdigest()


def get_or_synthesize(
    text: str, voice: str, rate_percent: int, episode_id: int, line_index: int, db: Session
) -> tuple[Path, float]:
    """Trả về (audio_path, duration_seconds), tái dùng cache theo hash (text, voice, rate_percent).

    Cache theo nội dung nên khi chỉ đổi bước sau (VD sửa blur) không phải gọi lại edge-tts.
    Cache hit chỉ khi hash khớp VÀ file còn tồn tại trên đĩa (tránh trả path đã bị xoá tay)."""
    content_hash = _content_hash(text, voice, rate_percent)
    cached = db.query(TtsCache).filter_by(content_hash=content_hash).first()
    if cached and Path(cached.file_path).exists():
        return Path(cached.file_path), cached.duration_seconds

    dest_path = get_episode_dir(episode_id) / "tts_lines" / f"line{line_index}_rate{rate_percent}.mp3"
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    EdgeTtsSynthesizer().synthesize_sync(text, voice, rate_percent, dest_path)
    duration = probe_audio_duration(dest_path)

    if cached:
        # hash khớp nhưng file mất trên đĩa -> synth lại + cập nhật bản ghi cũ
        cached.file_path = str(dest_path)
        cached.duration_seconds = duration
    else:
        db.add(
            TtsCache(
                content_hash=content_hash,
                text=text,
                voice=voice,
                rate_percent=rate_percent,
                file_path=str(dest_path),
                duration_seconds=duration,
            )
        )
    db.commit()
    return dest_path, duration
