import re
import subprocess
from typing import Callable

ProgressCallback = Callable[[float], None]

OUT_TIME_MS_RE = re.compile(r"out_time_ms=(\d+)")


def run_ffmpeg(
    args: list[str], total_duration_seconds: float, on_progress: ProgressCallback | None = None
) -> None:
    """Chạy ffmpeg qua subprocess, đọc stdout theo dòng, parse `out_time_ms=` in ra bởi
    `-progress pipe:1` (đáng tin cậy hơn parse `-stats` mặc định) để tính % tiến độ.
    Dùng chung cho Phase 4 (blur render) / 5 (burn subtitle) / 6 (tts mux) / 7 (export)."""
    cmd = ["ffmpeg", "-y", *args, "-progress", "pipe:1", "-nostats"]
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)

    output_lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        output_lines.append(line)
        match = OUT_TIME_MS_RE.search(line)
        if match and on_progress and total_duration_seconds > 0:
            elapsed = int(match.group(1)) / 1_000_000
            on_progress(min(100.0, elapsed / total_duration_seconds * 100))

    process.wait()
    if process.returncode != 0:
        raise RuntimeError(f"ffmpeg exited {process.returncode}: {''.join(output_lines)[-2000:]}")
