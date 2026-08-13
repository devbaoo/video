from pathlib import Path

import yt_dlp

from app.core.cookies import get_cookie_path
from app.downloaders.base import DownloadError, DownloadResult, ProgressCallback, VideoDownloader
from app.downloaders.url_utils import detect_platform


class YtDlpAdapter(VideoDownloader):
    name = "yt-dlp"

    def download(
        self, url: str, dest_dir: Path, on_progress: ProgressCallback | None = None
    ) -> DownloadResult:
        def hook(d: dict) -> None:
            if on_progress and d.get("status") == "downloading" and d.get("total_bytes"):
                on_progress(d["downloaded_bytes"] / d["total_bytes"] * 100)

        opts = {
            "outtmpl": str(dest_dir / "%(id)s.%(ext)s"),
            "format": "bestvideo+bestaudio/best",
            "merge_output_format": "mp4",
            "progress_hooks": [hook],
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
        }
        cookie_path = get_cookie_path(detect_platform(url))
        if cookie_path:
            opts["cookiefile"] = str(cookie_path)

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                filepath = Path(ydl.prepare_filename(info))
        except yt_dlp.utils.DownloadError as e:
            raise DownloadError(self.name, str(e)) from e

        return DownloadResult(
            file_path=filepath, title=info.get("title", filepath.stem), adapter_name=self.name
        )
