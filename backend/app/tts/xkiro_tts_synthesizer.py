import logging
import time
from pathlib import Path
from typing import ClassVar

logger = logging.getLogger(__name__)

_XKIRO_MODEL = "xkiro-voice"
_MAX_RETRIES = 3
_RETRY_BASE_DELAY = 1.0  # seconds; doubles each attempt (1 → 2 → 4)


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
        for attempt in range(1, _MAX_RETRIES + 1):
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
                logger.warning(
                    "xkiro TTS HTTP %d (attempt %d/%d) voice=%s — retrying",
                    exc.status_code, attempt, _MAX_RETRIES, voice,
                )

            except (APIConnectionError, RuntimeError) as exc:
                last_exc = exc
                logger.warning(
                    "xkiro TTS transient error (attempt %d/%d) voice=%s: %s — retrying",
                    attempt, _MAX_RETRIES, voice, exc,
                )

            if attempt < _MAX_RETRIES:
                time.sleep(_RETRY_BASE_DELAY * (2 ** (attempt - 1)))

        assert last_exc is not None
        raise last_exc
