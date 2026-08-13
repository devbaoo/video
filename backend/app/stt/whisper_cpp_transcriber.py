import subprocess
from pathlib import Path

from app.core.config import get_settings
from app.stt.base import Transcriber, TranscriptionError, TranscriptionResult, parse_srt_segments


class WhisperCppTranscriber(Transcriber):
    name = "whisper.cpp"

    def transcribe(self, audio_path: Path, language: str = "zh") -> TranscriptionResult:
        settings = get_settings()
        if not settings.whisper_cpp_binary_path or not settings.whisper_cpp_model_path:
            raise TranscriptionError(self.name, "whisper_cpp_binary_path/model_path chưa cấu hình")

        cmd = [
            settings.whisper_cpp_binary_path,
            "-m", settings.whisper_cpp_model_path,
            "-f", str(audio_path),
            "-l", language,
            "-osrt",
            "-of", str(audio_path.with_suffix("")),
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
        except FileNotFoundError as e:
            raise TranscriptionError(self.name, f"binary not found: {e}") from e

        if result.returncode != 0:
            raise TranscriptionError(self.name, result.stderr[-2000:])

        srt_path = audio_path.with_suffix(".srt")
        if not srt_path.exists():
            raise TranscriptionError(self.name, "no .srt output produced")

        segments = parse_srt_segments(srt_path.read_text(encoding="utf-8"))
        return TranscriptionResult(segments=segments, language=language)
