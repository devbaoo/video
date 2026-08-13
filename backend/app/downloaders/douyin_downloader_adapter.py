import subprocess
import sys
from pathlib import Path

from app.core.config import get_settings
from app.downloaders.base import DownloadError, DownloadResult, ProgressCallback, VideoDownloader


class DouyinDownloaderAdapter(VideoDownloader):
    """Wraps jiji262/douyin-downloader (CLI: `python run.py -u <url> -p <dest_dir>`).

    Tool render tiến độ bằng rich progress bar (ANSI redraw), không có dòng "XX%" đơn giản
    để parse qua regex như BBDown -> chạy đồng bộ, không có progress callback.
    """

    name = "douyin-downloader"

    def download(
        self, url: str, dest_dir: Path, on_progress: ProgressCallback | None = None
    ) -> DownloadResult:
        script_path = get_settings().douyin_downloader_script_path
        if not script_path:
            raise DownloadError(self.name, "douyin_downloader_script_path chưa được cấu hình")

        cmd = [sys.executable, script_path, "-u", url, "-p", str(dest_dir)]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
        except FileNotFoundError as e:
            raise DownloadError(self.name, f"script not found: {e}") from e

        if result.returncode != 0:
            raise DownloadError(self.name, (result.stdout + result.stderr)[-2000:])

        video_files = sorted(
            dest_dir.glob("**/*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        if not video_files:
            raise DownloadError(self.name, "no .mp4 output found after run")

        if on_progress:
            on_progress(100.0)

        return DownloadResult(file_path=video_files[0], title=video_files[0].stem, adapter_name=self.name)
