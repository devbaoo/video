import io
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from app.models.blur_region import BlurRegion
from app.video.blur_filter_builder import build_blur_filter_complex
from app.video.ffmpeg_runner import run_ffmpeg
from app.video.frame_extractor import extract_frame_jpeg


def _make_testsrc_clip(output_path: Path, duration: float = 5.0, size: str = "320x240", rate: int = 25) -> None:
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"testsrc=duration={duration}:size={size}:rate={rate}",
        str(output_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def _laplacian_variance(jpeg_bytes: bytes, crop_box: tuple[int, int, int, int] | None = None) -> float:
    """crop_box (left, upper, right, lower): đo variance chỉ trong vùng blur, vì vùng blur chỉ chiếm
    một phần nhỏ khung hình 320x240 — đo cả khung hình sẽ pha loãng chênh lệch tới mức không đo được
    (⚠️ GIẢ ĐỊNH — CẦN XÁC NHẬN, xem phase-4 doc mục Vấn đề tồn đọng)."""
    img = Image.open(io.BytesIO(jpeg_bytes)).convert("L")
    if crop_box is not None:
        img = img.crop(crop_box)
    arr = np.asarray(img, dtype=np.float64)
    laplacian = (
        -4 * arr[1:-1, 1:-1]
        + arr[:-2, 1:-1]
        + arr[2:, 1:-1]
        + arr[1:-1, :-2]
        + arr[1:-1, 2:]
    )
    return float(laplacian.var())


def test_blur_render_reduces_sharpness_within_active_range(tmp_path):
    input_path = tmp_path / "input.mp4"
    _make_testsrc_clip(input_path)

    region = BlurRegion(
        keyframes_json=[
            {"timestamp": 1.0, "x": 50.0, "y": 50.0, "w": 100.0, "h": 100.0},
            {"timestamp": 3.0, "x": 50.0, "y": 50.0, "w": 100.0, "h": 100.0},
        ],
        start_time_seconds=1.0,
        end_time_seconds=3.0,
    )
    filter_complex = build_blur_filter_complex([region])

    output_path = tmp_path / "output.mp4"
    args = ["-i", str(input_path), "-filter_complex", filter_complex, "-map", "[vout]", str(output_path)]
    run_ffmpeg(args, total_duration_seconds=5.0)

    frame_before = extract_frame_jpeg(output_path, 0.5)
    frame_during = extract_frame_jpeg(output_path, 2.0)
    frame_after = extract_frame_jpeg(output_path, 4.0)

    region_box = (50, 50, 150, 150)
    variance_before = _laplacian_variance(frame_before, region_box)
    variance_during = _laplacian_variance(frame_during, region_box)
    variance_after = _laplacian_variance(frame_after, region_box)

    assert variance_during < variance_before * 0.5
    assert variance_during < variance_after * 0.5
