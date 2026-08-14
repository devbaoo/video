from pathlib import Path
from typing import TYPE_CHECKING, Literal

from app.core.config import get_settings
from app.core.media_probe import probe_video_metadata
from app.video.ffmpeg_runner import run_ffmpeg

if TYPE_CHECKING:
    from app.tts.sync_adjuster import LineSyncResult


def build_narration_filter_complex(sync_results: list["LineSyncResult"]) -> str:
    """Sinh chuỗi filter_complex cho narration track (tách khỏi phần chạy ffmpeg để test string thuần,
    giống blur_filter_builder ở Phase 4).

    Mỗi dòng: adelay đẩy audio tới đúng `actual_start` (ms), rồi amix tất cả lại. amix chia biên độ
    theo SỐ INPUT bất kể có overlap hay không -> nhân bù `volume={n}` để không bị nhỏ tiếng."""
    n = len(sync_results)
    parts = []
    for i, r in enumerate(sync_results):
        delay_ms = int(r.actual_start * 1000)
        parts.append(f"[{i}:a]adelay={delay_ms}|{delay_ms}[a{i}]")
    mix_inputs = "".join(f"[a{i}]" for i in range(n))
    parts.append(
        f"{mix_inputs}amix=inputs={n}:duration=longest:dropout_transition=0,volume={n}[narration]"
    )
    return ";".join(parts)


def build_narration_track(
    sync_results: list["LineSyncResult"], total_duration_seconds: float, dest_path: Path
) -> Path:
    """Ghép các audio dòng đã đồng bộ thành 1 track narration duy nhất, cắt đúng độ dài video gốc."""
    inputs: list[str] = []
    for r in sync_results:
        inputs += ["-i", str(r.audio_path)]
    filter_complex = build_narration_filter_complex(sync_results)
    cmd = [
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "[narration]",
        "-t", str(total_duration_seconds),
        str(dest_path),
    ]
    run_ffmpeg(cmd, total_duration_seconds=total_duration_seconds)
    return dest_path


def mix_with_background(
    video_path: Path, narration_path: Path, mode: Literal["keep_low", "mute"], dest_path: Path
) -> Path:
    """Trộn narration với audio nền gốc của video. `mute` = bỏ hẳn tiếng gốc; `keep_low` = giữ nền
    ở âm lượng nhỏ (settings.narration_background_volume). GỌI TỪ Phase 7 (exporter), không gọi ở
    tts_service — xem "Quyết định thiết kế" trong phase-6 doc."""
    if mode == "mute":
        cmd = [
            "-i", str(video_path), "-i", str(narration_path),
            "-map", "0:v", "-map", "1:a", "-c:v", "copy", str(dest_path),
        ]
    else:
        bg_volume = get_settings().narration_background_volume
        filter_complex = (
            f"[0:a]volume={bg_volume}[bg];"
            f"[1:a][bg]amix=inputs=2:duration=first:dropout_transition=0[aout]"
        )
        cmd = [
            "-i", str(video_path), "-i", str(narration_path),
            "-filter_complex", filter_complex,
            "-map", "0:v", "-map", "[aout]", "-c:v", "copy", str(dest_path),
        ]
    run_ffmpeg(cmd, total_duration_seconds=probe_video_metadata(video_path).duration_seconds)
    return dest_path
