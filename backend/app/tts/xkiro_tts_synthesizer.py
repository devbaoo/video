import logging
import threading
import time
from pathlib import Path
from typing import ClassVar

logger = logging.getLogger(__name__)

_XKIRO_MODEL = "xkiro-voice"
_MAX_RETRIES = 5
_RETRY_BASE_DELAY = 1.0    # base for transient errors (1 → 2 → 4 → 8 → 16)
_RATE_LIMIT_BASE_DELAY = 3.0  # base for 429 specifically (3 → 6 → 12 → 24 → 48)

# Token bucket rate limiter: at most 1 request per _REQUEST_INTERVAL seconds.
# Prevents 429s from parallel workers by throttling outgoing requests globally.
_rate_lock = threading.Lock()
_last_request_time: float = 0.0
_REQUEST_INTERVAL = 0.4  # seconds between requests (≈ 2.5 req/s max)


class XkiroTtsSynthesizer:
    """TTS via xkiro API (OpenAI-compatible /audio/speech endpoint).

    Replaces EdgeTtsSynthesizer — same interface so tts_cache_repo needs no logic change.
    rate_percent is converted to the API's speed param (1.0 = normal, 1.15 = +15%, etc.).
    Retries up to _MAX_RETRIES times on transient errors (network, 429, 5xx).
    """

    name: ClassVar[str] = "xkiro-voice"

    def synthesize_sync(self, text: str, voice: str, rate_percent: int, dest_path: Path) -> None:
        from openai import APIConnectionError, APIStatusError, OpenAI
        from app.core.config import get_settings

        settings = get_settings()
        client = OpenAI(
            base_url=settings.openrouter_base_url,
            api_key=settings.openrouter_api_key,
        )

        speed = max(0.25, min(4.0, 1.0 + rate_percent / 100.0))
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        last_exc: Exception | None = None
        global _last_request_time
        for attempt in range(1, _MAX_RETRIES + 1):
            with _rate_lock:
                now = time.monotonic()
                wait = _REQUEST_INTERVAL - (now - _last_request_time)
                if wait > 0:
                    time.sleep(wait)
                _last_request_time = time.monotonic()
            try:
                response = client.audio.speech.create(
                    model=_XKIRO_MODEL,
                    voice=voice,
                    input=text,
                    response_format="mp3",
                    speed=speed,
                )
                audio_bytes = response.content
                if not audio_bytes:
                    raise RuntimeError("xkiro returned empty audio body")

                dest_path.write_bytes(audio_bytes)
                logger.debug("xkiro TTS saved %d bytes -> %s", len(audio_bytes), dest_path)
                return

            except APIStatusError as exc:
                # 4xx client errors (bad voice name, invalid input) — không retry vô ích
                if exc.status_code < 500 and exc.status_code != 429:
                    raise
                last_exc = exc
                is_rate_limit = exc.status_code == 429
                logger.warning(
                    "xkiro TTS HTTP %d (attempt %d/%d) voice=%s — retrying",
                    exc.status_code, attempt, _MAX_RETRIES, voice,
                )
                if attempt < _MAX_RETRIES:
                    base = _RATE_LIMIT_BASE_DELAY if is_rate_limit else _RETRY_BASE_DELAY
                    time.sleep(base * (2 ** (attempt - 1)))
                continue

            except (APIConnectionError, RuntimeError) as exc:
                last_exc = exc
                logger.warning(
                    "xkiro TTS transient error (attempt %d/%d) voice=%s: %s — retrying",
                    attempt, _MAX_RETRIES, voice, exc,
                )
                if attempt < _MAX_RETRIES:
                    time.sleep(_RETRY_BASE_DELAY * (2 ** (attempt - 1)))
                continue

        assert last_exc is not None
        raise last_exc
