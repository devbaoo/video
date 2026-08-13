from pathlib import Path

import httpx

from app.core.config import get_settings
from app.downloaders.base import DownloadError, DownloadResult, ProgressCallback, VideoDownloader


class DouyinTikTokApiAdapter(VideoDownloader):
    """Wraps Evil0ctal/Douyin_TikTok_Download_API (HTTP microservice, FastAPI).

    Gọi GET /api/hybrid/video_data?url=...&minimal=true để lấy metadata + direct video URL
    (field video_data.nwm_video_url_HQ), sau đó tự stream-download file về dest_dir.
    """

    name = "douyin-tiktok-api"

    def download(
        self, url: str, dest_dir: Path, on_progress: ProgressCallback | None = None
    ) -> DownloadResult:
        base_url = get_settings().douyin_tiktok_api_base_url
        try:
            with httpx.Client(base_url=base_url, timeout=30.0) as client:
                resp = client.get("/api/hybrid/video_data", params={"url": url, "minimal": "true"})
                resp.raise_for_status()
                payload = resp.json()

            data = payload["data"]
            if data.get("type") != "video":
                raise DownloadError(self.name, f"unsupported data type: {data.get('type')!r}")

            video_url = data["video_data"]["nwm_video_url_HQ"]
            if not video_url:
                raise DownloadError(self.name, "nwm_video_url_HQ empty in response")

            video_id = data.get("video_id", "video")
            title = data.get("desc") or str(video_id)
            dest_path = dest_dir / f"{video_id}.mp4"

            with httpx.stream("GET", video_url, timeout=60.0) as stream_resp:
                stream_resp.raise_for_status()
                total = stream_resp.headers.get("Content-Length")
                total_bytes = int(total) if total else None
                downloaded = 0
                with open(dest_path, "wb") as f:
                    for chunk in stream_resp.iter_bytes():
                        f.write(chunk)
                        downloaded += len(chunk)
                        if on_progress and total_bytes:
                            on_progress(downloaded / total_bytes * 100)
        except DownloadError:
            raise
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
            raise DownloadError(self.name, str(e)) from e

        return DownloadResult(file_path=dest_path, title=title, adapter_name=self.name)
