import pysubs2
import pytest

from app.schemas.subtitle_style import SubtitleStyleConfig
from app.subtitle.ass_converter import SrtToAssConverter

SAMPLE_SRT = """1
00:00:00,000 --> 00:00:02,000
Xin chao cac ban

2
00:00:02,500 --> 00:00:05,000
Hom nay troi dep qua
"""


@pytest.fixture()
def srt_path(tmp_path):
    path = tmp_path / "sample.srt"
    path.write_text(SAMPLE_SRT, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "config",
    [
        SubtitleStyleConfig(position="bottom", font_family="Noto Sans", font_size=42, background_box=False),
        SubtitleStyleConfig(position="top", font_family="Be Vietnam Pro", font_size=30, background_box=False),
        SubtitleStyleConfig(position="middle", font_family="Noto Sans", font_size=50, background_box=True),
    ],
)
def test_convert_style_roundtrips_through_ass(srt_path, config):
    ass_path, warnings = SrtToAssConverter().convert(srt_path, config, video_width=1920, video_height=1080)

    assert ass_path.exists()
    reloaded = pysubs2.load(str(ass_path))
    style = reloaded.styles["Default"]

    assert style.fontname == config.font_family
    assert style.fontsize == config.font_size
    from app.subtitle.ass_converter import ALIGNMENT_MAP

    assert style.alignment == ALIGNMENT_MAP[config.position]
    assert style.marginv == config.margin_vertical
    assert reloaded.info["PlayResX"] == "1920"
    assert reloaded.info["PlayResY"] == "1080"
    assert warnings == []

    if config.background_box:
        assert style.borderstyle == 3


def test_convert_playres_matches_video_dimensions(srt_path):
    config = SubtitleStyleConfig()
    ass_path, _ = SrtToAssConverter().convert(srt_path, config, video_width=1280, video_height=720)

    reloaded = pysubs2.load(str(ass_path))
    assert reloaded.info["PlayResX"] == "1280"
    assert reloaded.info["PlayResY"] == "720"


def test_convert_reports_warning_when_line_exceeds_max_lines(srt_path):
    config = SubtitleStyleConfig(max_chars_per_line=5, max_lines=1)

    _, warnings = SrtToAssConverter().convert(srt_path, config, video_width=1920, video_height=1080)

    assert len(warnings) == 2
