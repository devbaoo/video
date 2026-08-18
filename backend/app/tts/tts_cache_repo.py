import hashlib
import threading
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.audio_probe import probe_audio_duration
from app.core.storage import get_episode_dir
from app.models.tts_cache import TtsCache
from app.tts.xkiro_tts_synthesizer import XkiroTtsSynthesizer

# Serializes DB writes across threads — HTTP synthesis (slow) happens outside this lock.
_write_lock = threading.Lock()


def _content_hash(text: str, voice: str, rate_percent: int) -> str:
    return hashlib.sha256(f"{text}|{voice}|{rate_percent}".encode()).hexdigest()


def get_or_synthesize(
    text: str, voice: str, rate_percent: int, episode_id: int, line_index: int, db: Session
) -> tuple[Path, float]:
    """Trả về (audio_path, duration_seconds), tái dùng cache theo hash (text, voice, rate_percent).

    Cache theo nội dung nên khi chỉ đổi bước sau (VD sửa blur) không phải gọi lại edge-tts.
    Cache hit chỉ khi hash khớp VÀ file còn tồn tại trên đĩa (tránh trả path đã bị xoá tay).
    Thread-safe: HTTP synthesis runs in parallel; DB writes are serialized via _write_lock."""
    content_hash = _content_hash(text, voice, rate_percent)
    cached = db.query(TtsCache).filter_by(content_hash=content_hash).first()
    if cached and Path(cached.file_path).exists():
        return Path(cached.file_path), cached.duration_seconds

    # HTTP synthesis — runs in parallel across threads (no lock held).
    dest_path = get_episode_dir(episode_id) / "tts_lines" / f"line{line_index}_rate{rate_percent}.mp3"
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    XkiroTtsSynthesizer().synthesize_sync(text, voice, rate_percent, dest_path)

    if not dest_path.exists() or dest_path.stat().st_size == 0:
        dest_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"TTS produced empty file for line {line_index} "
            f"(voice={voice}, rate={rate_percent}%, text={text!r:.40})"
        )
    duration = probe_audio_duration(dest_path)
    if duration <= 0.0:
        dest_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"TTS produced zero-duration audio for line {line_index} "
            f"(voice={voice}, rate={rate_percent}%, text={text!r:.40})"
        )

    # DB write — serialized to avoid concurrent-write conflicts on SQLite.
    with _write_lock:
        # Re-check in case another thread synthesized the same text concurrently.
        cached = db.query(TtsCache).filter_by(content_hash=content_hash).first()
        if cached and Path(cached.file_path).exists():
            return Path(cached.file_path), cached.duration_seconds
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
