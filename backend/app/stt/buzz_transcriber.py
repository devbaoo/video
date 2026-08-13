import re
import subprocess
from pathlib import Path

from app.core.config import get_settings
from app.stt.base import Transcriber, TranscriptionError, TranscriptionResult, TranscriptionSegment


class BuzzTranscriber(Transcriber):
    """
    Transcriber using Buzz app (https://github.com/chidiwilliams/buzz).

    Buzz must be installed on the system. On Windows, the installer adds
    Buzz.exe to PATH. If not in PATH, set BUZZ_BINARY_PATH in settings.

    Buzz supports large-v3-turbo via HuggingFace backend:
    buzz add --model-type huggingface --hfid "openai/whisper-large-v3-turbo" ...
    """
    name = "buzz"

    def transcribe(self, audio_path: Path, language: str = "zh") -> TranscriptionResult:
        settings = get_settings()

        # Buzz binary path - default "buzz" assumes it's in PATH
        buzz_binary = settings.buzz_binary_path or "buzz"

        # Model config - use HuggingFace backend for large-v3-turbo support
        model_type = "huggingface"
        model_id = f"openai/whisper-{settings.whisper_model_size}"

        # Output file path - Buzz outputs SRT with timestamp in filename
        # Example: "audio_zh (transcribed on 13-Aug-2026 20-28-07).srt"
        # We'll search for it after transcription completes
        output_dir = audio_path.parent
        audio_stem = audio_path.stem  # "audio_zh"

        # Build command
        cmd = [
            buzz_binary, "add",
            "--task", "transcribe",
            "--model-type", model_type,
            "--hfid", model_id,
            "--language", language,
            "--srt",
            "--hide-gui",  # Don't show GUI window
            str(audio_path),
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=600,  # 10 minutes timeout
                check=False,
            )
        except FileNotFoundError as e:
            raise TranscriptionError(
                self.name,
                f"Buzz binary not found at '{buzz_binary}'. "
                f"Please install Buzz from https://github.com/chidiwilliams/buzz or set BUZZ_BINARY_PATH in settings."
            ) from e
        except subprocess.TimeoutExpired as e:
            raise TranscriptionError(self.name, f"Transcription timed out after 10 minutes") from e

        if result.returncode != 0:
            raise TranscriptionError(
                self.name,
                f"Buzz command failed with exit code {result.returncode}. "
                f"Stderr: {result.stderr[-2000:]}"
            )

        # Wait and search for SRT file - Buzz creates files with timestamp in filename
        import time
        import glob
        max_wait = 30  # 30 seconds
        waited = 0
        output_srt = None

        while output_srt is None and waited < max_wait:
            # Search for SRT files matching pattern: "audio_zh*.srt" or "audio_zh (transcribed*.srt"
            pattern = str(output_dir / f"{audio_stem}*.srt")
            matches = list(glob.glob(pattern))

            if matches:
                # Get the newest file
                output_srt = Path(max(matches, key=lambda p: Path(p).stat().st_mtime))
                break

            time.sleep(1)
            waited += 1

        if output_srt is None:
            raise TranscriptionError(
                self.name,
                f"Buzz did not produce SRT output in {output_dir}. "
                f"Searched pattern: {audio_stem}*.srt. "
                f"Stdout: {result.stdout[-1000:]} Stderr: {result.stderr[-1000:]}"
            )

        # Parse SRT file
        segments = self._parse_srt(output_srt)

        return TranscriptionResult(segments=segments, language=language)

    def _parse_srt(self, srt_path: Path) -> list[TranscriptionSegment]:
        """Parse SRT file into TranscriptionSegments."""
        import srt

        try:
            srt_content = srt_path.read_text(encoding="utf-8")
            subs = list(srt.parse(srt_content))
        except Exception as e:
            raise TranscriptionError(self.name, f"Failed to parse SRT file: {e}") from e

        segments = []
        for sub in subs:
            segments.append(
                TranscriptionSegment(
                    index=sub.index,
                    start_seconds=sub.start.total_seconds(),
                    end_seconds=sub.end.total_seconds(),
                    text=sub.content.strip(),
                )
            )

        return segments
