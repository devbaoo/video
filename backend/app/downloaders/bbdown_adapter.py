import re
from pathlib import Path

from app.core.config import get_settings
from app.downloaders.base import DownloadError, DownloadResult, ProgressCallback, VideoDownloader
from app.downloaders.runner import run_with_progress

BBDOWN_PROGRESS_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)%")


class BBDownAdapter(VideoDownloader):
    name = "BBDown"

    def download(
        self, url: str, dest_dir: Path, on_progress: ProgressCallback | None = None
    ) -> DownloadResult:
        binary = get_settings().bbdown_path or "BBDown"
        cmd = [
            binary, url,
            "-q", "8K 超高清, 1080P 高码率, HDR",
            "-e", "hevc,av1,avc",
            "--work-dir", str(dest_dir),
        ]
        try:
            returncode, output = run_with_progress(cmd, BBDOWN_PROGRESS_RE, on_progress, cwd=dest_dir)
        except FileNotFoundError as e:
            raise DownloadError(self.name, f"binary not found on PATH: {e}") from e

        if returncode != 0:
            raise DownloadError(self.name, output[-2000:])

        video_files = sorted(dest_dir.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not video_files:
            raise DownloadError(self.name, "no .mp4 output found after run")

        return DownloadResult(file_path=video_files[0], title=video_files[0].stem, adapter_name=self.name)
