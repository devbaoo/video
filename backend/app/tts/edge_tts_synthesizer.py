import asyncio
import logging
from pathlib import Path
from typing import ClassVar

logger = logging.getLogger(__name__)

# edge-tts thỉnh thoảng trả `NoAudioReceived` cho 1 request hợp lệ (server Microsoft chập chờn,
# hay gặp khi bắn nhiều request liên tiếp). Thực nghiệm: retry gần như luôn thành công ở lần 2.
# Xem "Nhật ký triển khai thực tế" phase-6 doc.
_MAX_RETRIES = 3
_RETRY_DELAY_SECONDS = 0.6


class EdgeTtsSynthesizer:
    """Wrapper mỏng quanh `edge_tts.Communicate`. Interface tối giản để sau này có thể
    cắm ElevenLabs/FPT.AI (chỉ cần cùng chữ ký `synthesize`/`synthesize_sync`)."""

    name: ClassVar[str] = "edge-tts"

    async def synthesize(self, text: str, voice: str, rate_percent: int, dest_path: Path) -> None:
        import edge_tts
        from edge_tts.exceptions import NoAudioReceived

        rate_str = f"{'+' if rate_percent >= 0 else ''}{rate_percent}%"
        last_exc: Exception | None = None
        for attempt in range(1, _MAX_RETRIES + 1):
            try:
                communicate = edge_tts.Communicate(text, voice, rate=rate_str)
                await communicate.save(str(dest_path))
                return
            except NoAudioReceived as exc:
                last_exc = exc
                logger.warning(
                    "edge-tts NoAudioReceived (attempt %d/%d) for text=%r rate=%s — retrying",
                    attempt,
                    _MAX_RETRIES,
                    text[:40],
                    rate_str,
                )
                if attempt < _MAX_RETRIES:
                    await asyncio.sleep(_RETRY_DELAY_SECONDS)
        assert last_exc is not None
        raise last_exc

    def synthesize_sync(self, text: str, voice: str, rate_percent: int, dest_path: Path) -> None:
        """Bọc `asyncio.run` để Celery task (chạy sync) gọi được — đủ cho MVP, không cần
        chuyển Celery sang async worker."""
        asyncio.run(self.synthesize(text, voice, rate_percent, dest_path))
