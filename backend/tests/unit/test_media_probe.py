import json
from unittest.mock import MagicMock, patch

import pytest

from app.core.media_probe import probe_video_metadata

FAKE_FFPROBE_OUTPUT = {
    "streams": [
        {
            "index": 0,
            "codec_name": "h264",
            "codec_type": "video",
            "width": 1920,
            "height": 1080,
            "duration": "123.456000",
        },
        {
            "index": 1,
            "codec_name": "aac",
            "codec_type": "audio",
        },
    ],
    "format": {
        "filename": "sample.mp4",
        "duration": "123.456000",
        "size": "10485760",
    },
}


def test_probe_video_metadata_parses_output():
    fake_result = MagicMock(returncode=0, stdout=json.dumps(FAKE_FFPROBE_OUTPUT), stderr="")
    with patch("app.core.media_probe.subprocess.run", return_value=fake_result) as mock_run:
        metadata = probe_video_metadata("sample.mp4")

    mock_run.assert_called_once()
    assert metadata.duration_seconds == pytest.approx(123.456)
    assert metadata.width == 1920
    assert metadata.height == 1080
    assert metadata.video_codec == "h264"


def test_probe_video_metadata_raises_on_ffprobe_failure():
    fake_result = MagicMock(returncode=1, stdout="", stderr="no such file")
    with patch("app.core.media_probe.subprocess.run", return_value=fake_result):
        with pytest.raises(RuntimeError):
            probe_video_metadata("missing.mp4")


def test_probe_video_metadata_raises_when_binary_missing():
    with patch("app.core.media_probe.subprocess.run", side_effect=FileNotFoundError()):
        with pytest.raises(RuntimeError):
            probe_video_metadata("sample.mp4")
