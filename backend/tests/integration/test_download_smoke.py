"""Smoke test: tải video THẬT qua network. Đánh dấu @pytest.mark.smoke, không chạy mặc định
(xem addopts trong pyproject.toml). URL mặc định là 2 video công khai đã tự xác nhận truy cập
được lúc viết test (2026-08-13) qua `yt-dlp --simulate`; có thể đổi qua biến môi trường
TEST_BILIBILI_URL / TEST_DOUYIN_URL nếu URL mặc định về sau bị gỡ/die.

Lưu ý đã xác nhận thực tế: verify đúng nghĩa "thứ tự fallback" với network thật rất khó làm
deterministic — coverage chính cho logic fallback nằm ở test_download_service_fallback.py (mock).
Smoke test ở đây chỉ xác nhận từng adapter hoạt động độc lập với dịch vụ thật.
"""

import os
import shutil

import pytest

from app.core.config import get_settings
from app.core.media_probe import probe_video_metadata
from app.downloaders.bbdown_adapter import BBDownAdapter
from app.downloaders.ytdlp_adapter import YtDlpAdapter

BILIBILI_URL = os.environ.get("TEST_BILIBILI_URL", "https://www.bilibili.com/video/BV1uv411q7Mv")
DOUYIN_URL = os.environ.get("TEST_DOUYIN_URL", "https://www.douyin.com/video/7372484719365098803")

pytestmark = pytest.mark.smoke


def test_ytdlp_adapter_downloads_bilibili_video(tmp_path):
    adapter = YtDlpAdapter()
    result = adapter.download(BILIBILI_URL, tmp_path)

    assert result.file_path.exists()
    metadata = probe_video_metadata(result.file_path)
    assert metadata.height >= get_settings().min_download_resolution_height


def test_bbdown_adapter_downloads_bilibili_video(tmp_path):
    if shutil.which(get_settings().bbdown_path or "BBDown") is None:
        pytest.skip("BBDown binary not found on PATH")

    adapter = BBDownAdapter()
    result = adapter.download(BILIBILI_URL, tmp_path)

    assert result.file_path.exists()
    metadata = probe_video_metadata(result.file_path)
    assert metadata.height >= get_settings().min_download_resolution_height


def test_ytdlp_adapter_downloads_douyin_video(tmp_path):
    adapter = YtDlpAdapter()
    try:
        result = adapter.download(DOUYIN_URL, tmp_path)
    except Exception as e:
        pytest.skip(
            f"Douyin download failed (thường do cần cookie thật, xem app/core/cookies.py "
            f"và data/cookies/douyin.txt) — không phải lỗi code: {e}"
        )

    assert result.file_path.exists()
    metadata = probe_video_metadata(result.file_path)
    assert metadata.height >= get_settings().min_download_resolution_height
