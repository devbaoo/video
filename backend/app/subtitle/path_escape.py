from pathlib import Path


def escape_ffmpeg_filter_path(path: Path) -> str:
    """ffmpeg filter option (vd `ass=filename=...`) coi ':' là ký tự phân tách option
    -> ổ đĩa Windows kiểu 'C:' PHẢI escape thành 'C\\:'. Backslash cũng phải đổi thành '/'."""
    p = str(path.resolve()).replace("\\", "/")
    return p.replace(":", "\\:")
