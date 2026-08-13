import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class VideoMetadata:
    duration_seconds: float
    width: int
    height: int
    video_codec: str


def probe_video_metadata(path: Path) -> VideoMetadata:
    cmd = [
        "ffprobe",
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as e:
        raise RuntimeError(f"ffprobe binary not found: {e}") from e

    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {result.stderr[-2000:]}")

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"ffprobe returned invalid JSON for {path}: {e}") from e

    video_stream = next(
        (s for s in data.get("streams", []) if s.get("codec_type") == "video"), None
    )
    if video_stream is None:
        raise RuntimeError(f"no video stream found in ffprobe output for {path}")

    duration = data.get("format", {}).get("duration") or video_stream.get("duration")
    if duration is None:
        raise RuntimeError(f"could not determine duration for {path}")

    return VideoMetadata(
        duration_seconds=float(duration),
        width=int(video_stream["width"]),
        height=int(video_stream["height"]),
        video_codec=str(video_stream["codec_name"]),
    )
