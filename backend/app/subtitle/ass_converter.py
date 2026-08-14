from pathlib import Path

import pysubs2

from app.schemas.subtitle_style import SubtitleStyleConfig
from app.subtitle.word_wrap import wrap_text

ALIGNMENT_MAP = {
    "bottom": pysubs2.Alignment.BOTTOM_CENTER,
    "top": pysubs2.Alignment.TOP_CENTER,
    "middle": pysubs2.Alignment.MIDDLE_CENTER,
}  # ASS numpad alignment (center variants) — dùng Alignment enum, plain int bị pysubs2 deprecate


def _hex_to_ass_color(hex_color: str, alpha: float = 1.0) -> pysubs2.Color:
    """alpha: 0-1 theo quy ước UI (1 = đục hoàn toàn). ASS Color.a ngược lại
    (0 = đục hoàn toàn, 255 = trong suốt hoàn toàn) -> phải đảo dấu khi convert."""
    hex_color = hex_color.lstrip("#")
    r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    return pysubs2.Color(r, g, b, a=int(round((1 - alpha) * 255)))


class SrtToAssConverter:
    def convert(
        self, srt_path: Path, config: SubtitleStyleConfig, video_width: int, video_height: int
    ) -> tuple[Path, list[str]]:
        """Trả về (đường dẫn .ass, list cảnh báo dòng-quá-dài)."""
        subs = pysubs2.load(str(srt_path), encoding="utf-8")
        subs.info["PlayResX"] = str(video_width)  # BẮT BUỘC khớp resolution video thật,
        subs.info["PlayResY"] = str(video_height)  # nếu không vị trí/cỡ chữ sẽ sai tỉ lệ khi render

        style = pysubs2.SSAStyle()
        style.fontname = config.font_family
        style.fontsize = config.font_size
        style.primarycolor = _hex_to_ass_color(config.primary_color_hex)
        style.outlinecolor = _hex_to_ass_color(config.outline_color_hex)
        style.outline = config.outline_width
        style.shadow = 0
        style.alignment = ALIGNMENT_MAP[config.position]
        style.marginl = style.marginr = config.margin_horizontal
        style.marginv = config.margin_vertical
        if config.background_box:
            style.borderstyle = 3  # opaque box thay vì outline mỏng
            style.backcolor = _hex_to_ass_color(config.background_color_hex, alpha=config.background_opacity)
        subs.styles["Default"] = style

        warnings: list[str] = []
        for line in subs:
            line.style = "Default"
            wrapped = wrap_text(line.plaintext, config.max_chars_per_line, config.max_lines)
            line.text = wrapped.text_with_breaks
            if wrapped.exceeded_max_lines:
                warnings.append(f"Dòng tại {line.start}ms vượt {config.max_lines} dòng sau khi wrap")

        ass_path = srt_path.with_suffix(".ass")
        subs.save(str(ass_path))
        return ass_path, warnings
