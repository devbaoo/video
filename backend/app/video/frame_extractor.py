import subprocess
from pathlib import Path


def extract_frame_jpeg(video_path: Path, timestamp: float) -> bytes:
    """Trích 1 frame JPEG tại `timestamp` (giây) từ video, in ra stdout thay vì ghi file tạm.
    Dùng cho frontend hiển thị frame nền trong canvas editor, và integration test verify blur."""
    cmd = ["ffmpeg", "-y", "-ss", str(timestamp), "-i", str(video_path), "-frames:v", "1", "-f", "image2", "-"]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode(errors="replace")[-1000:])
    return result.stdout
