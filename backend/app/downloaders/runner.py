import re
import subprocess
from pathlib import Path

from app.downloaders.base import ProgressCallback


def run_with_progress(
    cmd: list[str],
    progress_pattern: re.Pattern,
    on_progress: ProgressCallback | None,
    cwd: Path | None = None,
) -> tuple[int, str]:
    """Chạy subprocess, đọc stdout theo dòng, match progress_pattern trên mỗi dòng
    (lấy match cuối cùng tìm thấy trong dòng đó, group 1 = số %), gọi on_progress(float).
    Trả về (returncode, full_output_last_4000_chars)."""
    process = subprocess.Popen(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    output_lines: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        output_lines.append(line)
        matches = progress_pattern.findall(line)
        if matches and on_progress:
            on_progress(float(matches[-1]))

    returncode = process.wait()
    full_output = "".join(output_lines)
    return returncode, full_output[-4000:]
