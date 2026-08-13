from pathlib import Path

from app.core.config import get_settings
from app.stt.base import Transcriber, TranscriptionError, TranscriptionResult, TranscriptionSegment
from app.stt.device import detect_device


class FasterWhisperTranscriber(Transcriber):
    name = "faster-whisper"

    def __init__(self, device: str | None = None, compute_type: str | None = None):
        self._device_override = device
        self._compute_type_override = compute_type

    def transcribe(self, audio_path: Path, language: str = "zh") -> TranscriptionResult:
        # Try stable_whisper first (better word-level timestamps), fall back to faster_whisper
        try:
            import stable_whisper
            use_stable = True
        except ImportError:
            from faster_whisper import WhisperModel
            use_stable = False

        if self._device_override is not None and self._compute_type_override is not None:
            device, compute_type = self._device_override, self._compute_type_override
        else:
            device, compute_type = detect_device()
        settings = get_settings()

        try:
            if use_stable:
                model = stable_whisper.load_faster_whisper(
                    settings.whisper_model_size, device=device, compute_type=compute_type,
                )
                result = model.transcribe(str(audio_path), language=language)
                segments = [
                    TranscriptionSegment(
                        index=i + 1, start_seconds=seg.start, end_seconds=seg.end, text=seg.text.strip()
                    )
                    for i, seg in enumerate(result.segments)
                ]
            else:
                # Native faster-whisper (no stable-ts)
                model = WhisperModel(settings.whisper_model_size, device=device, compute_type=compute_type)
                result, _ = model.transcribe(str(audio_path), language=language)
                segments = [
                    TranscriptionSegment(
                        index=i + 1, start_seconds=seg.start, end_seconds=seg.end, text=seg.text.strip()
                    )
                    for i, seg in enumerate(result)
                ]
        except Exception as e:  # CTranslate2/CUDA lỗi runtime (driver thiếu, out-of-memory...)
            raise TranscriptionError(self.name, str(e)) from e

        return TranscriptionResult(segments=segments, language=language)
