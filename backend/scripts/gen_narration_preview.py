"""Sinh 1 file narration.wav THẬT (edge-tts + ffmpeg) ra đường dẫn cố định để nghe thử tay.

Dùng lại đúng building block của smoke test (sync_line + build_narration_track) trên fixture
SRT tiếng Việt, KHÔNG cần video nguồn. Chạy:

    PYTHONIOENCODING=utf-8 PYTHONUTF8=1 ./.venv/Scripts/python.exe scripts/gen_narration_preview.py

Output: data/storage/tts_preview/narration.wav (+ các dòng lẻ line_*.mp3 để nghe từng câu).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.audio_probe import probe_audio_duration
from app.core.db import SessionLocal
from app.stt.base import parse_srt_segments
from app.tts.audio_muxer import build_narration_track
from app.tts.sync_adjuster import sync_line

FIXTURE = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "tts_sample_vi.srt"
VOICE = "vi-VN-HoaiMyNeural"
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "storage" / "tts_preview"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    lines = parse_srt_segments(FIXTURE.read_text(encoding="utf-8"))
    print(f"Fixture: {FIXTURE} ({len(lines)} dòng)")

    db = SessionLocal()
    try:
        episode_id = 999
        results = []
        for i, line in enumerate(lines):
            next_line = lines[i + 1] if i + 1 < len(lines) else None
            r = sync_line(line, next_line, VOICE, episode_id, db)
            results.append(r)
            actual = probe_audio_duration(r.audio_path)
            drift_ms = abs(actual - r.duration_seconds) * 1000
            flag = "  ⚠️WARN" if r.sync_warning else ""
            print(
                f"  line {r.index:>2}: intended={r.duration_seconds:.3f}s actual={actual:.3f}s "
                f"drift={drift_ms:>4.0f}ms rate={r.applied_rate_percent:+d}% "
                f"atempo={r.applied_atempo_factor:.3f}{flag}"
            )
    finally:
        db.close()

    total_duration = lines[-1].end_seconds + 1.0
    dest = OUT_DIR / "narration.wav"
    build_narration_track(results, total_duration, dest)
    narration_dur = probe_audio_duration(dest)
    print(f"\n✅ narration.wav: {dest}")
    print(f"   độ dài = {narration_dur:.3f}s (khung tổng = {total_duration:.3f}s)")
    print(f"   số dòng có sync_warning = {sum(1 for r in results if r.sync_warning)}/{len(results)}")


if __name__ == "__main__":
    main()
