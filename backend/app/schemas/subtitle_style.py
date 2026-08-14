from typing import Literal

from pydantic import BaseModel


class SubtitleStyleConfig(BaseModel):
    position: Literal["top", "bottom", "middle"] = "bottom"
    font_family: str = "Noto Sans"
    font_size: int = 42
    primary_color_hex: str = "#FFFFFF"
    outline_color_hex: str = "#000000"
    outline_width: float = 2.0
    background_box: bool = False
    background_color_hex: str = "#000000"
    background_opacity: float = 0.5
    margin_horizontal: int = 40
    margin_vertical: int = 60
    max_chars_per_line: int = 34
    max_lines: int = 2


class SubtitleBurnRequest(BaseModel):
    vi_track_id: int
    style: SubtitleStyleConfig = SubtitleStyleConfig()


class SubtitleBurnResponse(BaseModel):
    job_id: int
