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
        import stable_whisper

        if self._device_override is not None and self._compute_type_override is not None:
            device, compute_type = self._device_override, self._compute_type_override
        else:
            device, compute_type = detect_device()
        settings = get_settings()
        try:
            model = stable_whisper.load_faster_whisper(
                settings.whisper_model_size, device=device, compute_type=compute_type,
            )
            result = model.transcribe(str(audio_path), language=language, vad=True)
        except Exception as e:  # CTranslate2/CUDA lỗi runtime (driver thiếu, out-of-memory...)
            raise TranscriptionError(self.name, str(e)) from e

        segments = [
            TranscriptionSegment(
                index=i + 1, start_seconds=seg.start, end_seconds=seg.end, text=seg.text.strip()
            )
            for i, seg in enumerate(result.segments)
        ]
        return TranscriptionResult(segments=segments, language=language)
