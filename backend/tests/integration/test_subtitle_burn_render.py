import subprocess
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.media_probe import probe_video_metadata
from app.schemas.subtitle_style import SubtitleStyleConfig
from app.subtitle.ass_converter import SrtToAssConverter
from app.subtitle.path_escape import escape_ffmpeg_filter_path
from app.video.ffmpeg_runner import run_ffmpeg

SAMPLE_SRT = """1
00:00:00,000 --> 00:00:02,000
Xin chao cac ban

2
00:00:02,000 --> 00:00:04,000
Hom nay troi dep qua

3
00:00:04,000 --> 00:00:05,000
Tam biet
"""

FONT_PATH = Path(get_settings().subtitle_fonts_dir) / "NotoSans-Regular.ttf"

CONFIGS = [
    SubtitleStyleConfig(position="bottom", font_family="Noto Sans"),
    SubtitleStyleConfig(position="top", font_family="Noto Sans", font_size=36),
    SubtitleStyleConfig(position="bottom", font_family="Noto Sans", background_box=True),
]


def _make_testsrc_clip(output_path: Path, duration: float = 5.0, size: str = "320x240", rate: int = 25) -> None:
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"testsrc=duration={duration}:size={size}:rate={rate}",
        str(output_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(
    not FONT_PATH.exists(),
    reason=f"font bundle missing at {FONT_PATH} — see docs/phase-5-subtitle-burn.md",
)
@pytest.mark.parametrize("config", CONFIGS)
def test_burn_subtitle_renders_with_different_configs(tmp_path, config):
    input_path = tmp_path / "input.mp4"
    _make_testsrc_clip(input_path)

    srt_path = tmp_path / "sample.srt"
    srt_path.write_text(SAMPLE_SRT, encoding="utf-8")

    metadata = probe_video_metadata(input_path)
    ass_path, warnings = SrtToAssConverter().convert(srt_path, config, metadata.width, metadata.height)
    assert warnings == []

    fonts_dir = escape_ffmpeg_filter_path(Path(get_settings().subtitle_fonts_dir))
    ass_escaped = escape_ffmpeg_filter_path(ass_path)
    output_path = tmp_path / "output.mp4"

    run_ffmpeg(
        ["-i", str(input_path), "-vf", f"ass=filename='{ass_escaped}':fontsdir='{fonts_dir}'", str(output_path)],
        total_duration_seconds=metadata.duration_seconds,
    )

    assert output_path.exists()
    output_metadata = probe_video_metadata(output_path)
    assert abs(output_metadata.duration_seconds - metadata.duration_seconds) < 0.5
