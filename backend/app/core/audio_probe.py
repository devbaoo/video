import json
import subprocess
from pathlib import Path


def probe_audio_duration(path: Path) -> float:
    """Đo duration (giây) của 1 file audio bằng ffprobe.

    Tách riêng khỏi `media_probe.probe_video_metadata` vì với audio thuần (mp3/wav do
    edge-tts sinh ra) không có video stream — chỉ cần `format.duration`, không cần
    width/height/codec. Dùng cho Phase 6 (đo độ dài audio TTS để tính ratio đồng bộ)."""
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as e:
        raise RuntimeError(f"ffprobe binary not found: {e}") from e

    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {result.stderr[-1000:]}")

    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"ffprobe returned invalid JSON for {path}: {e}") from e

    duration = data.get("format", {}).get("duration")
    if duration is None:
        raise RuntimeError(f"could not determine audio duration for {path}")
    return float(duration)
