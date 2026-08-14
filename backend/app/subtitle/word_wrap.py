from dataclasses import dataclass


@dataclass
class WrapResult:
    text_with_breaks: str  # dùng "\N" (ASS newline literal, KHÔNG phải "\n")
    line_count: int
    exceeded_max_lines: bool


def wrap_text(text: str, max_chars_per_line: int, max_lines: int) -> WrapResult:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) > max_chars_per_line and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return WrapResult("\\N".join(lines), len(lines), len(lines) > max_lines)
