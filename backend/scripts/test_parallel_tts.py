"""Đo thời gian parallel TTS. Dùng subtitle_vi_v4.srt của episode 2.

Chạy:
    cd backend
    PYTHONUTF8=1 .venv/Scripts/python.exe scripts/test_parallel_tts.py [--clear-cache]

Nếu không --clear-cache: dùng TTS cache có sẵn (nếu có) → đo cache performance.
Nếu --clear-cache: xóa TtsCache rồi gọi lại API song song → đo parallel API performance.
"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CLEAR_CACHE = "--clear-cache" in sys.argv

VI_SRT = Path(__file__).resolve().parent.parent / "data/storage/2/subtitle_vi_v4.srt"
EPISODE_ID = 2
VOICE = "sweet-female-vietnamese"

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models.tts_cache import TtsCache
from app.stt.base import parse_srt_segments
from app.tts.sync_adjuster import sync_line
from app.tts.tts_cache_repo import _write_lock  # noqa: just verify import
from concurrent.futures import ThreadPoolExecutor, as_completed


def main() -> None:
    settings = get_settings()
    print(f"VI SRT: {VI_SRT}")

    lines = parse_srt_segments(VI_SRT.read_text(encoding="utf-8"))
    print(f"Lines: {len(lines)}")
    print(f"Voice: {VOICE}")
    print(f"Parallel workers: {settings.tts_parallel_workers}")

    db = SessionLocal()
    try:
        if CLEAR_CACHE:
            deleted = db.query(TtsCache).delete()
            db.commit()
            print(f"Cleared {deleted} TtsCache entries.")
        else:
            count = db.query(TtsCache).count()
            print(f"TtsCache has {count} entries.")

        print(f"\nRunning parallel TTS ({settings.tts_parallel_workers} workers)...")
        t0 = time.perf_counter()

        results = [None] * len(lines)

        def process_line(i):
            from app.core.db import SessionLocal as SL
            thread_db = SL()
            try:
                line = lines[i]
                next_line = lines[i + 1] if i + 1 < len(lines) else None
                return i, sync_line(line, next_line, VOICE, EPISODE_ID, thread_db)
            finally:
                thread_db.close()

        n_workers = min(settings.tts_parallel_workers, len(lines))
        with ThreadPoolExecutor(max_workers=n_workers) as executor:
            futures = {executor.submit(process_line, i): i for i in range(len(lines))}
            done_count = 0
            for future in as_completed(futures):
                i, result = future.result()
                results[i] = result
                done_count += 1
                if done_count % 50 == 0 or done_count == len(lines):
                    elapsed_so_far = time.perf_counter() - t0
                    print(f"  {done_count}/{len(lines)} done ({elapsed_so_far:.1f}s)")

        elapsed = time.perf_counter() - t0

        warnings = [r for r in results if r and r.sync_warning]
        print(f"\n=== RESULTS ===")
        print(f"Lines processed: {len([r for r in results if r])}/{len(lines)}")
        print(f"Time: {elapsed:.2f}s")
        print(f"Throughput: {len(lines)/elapsed:.1f} lines/s")
        print(f"Sync warnings: {len(warnings)}/{len(lines)}")

        # Print first few results
        for r in [results[i] for i in range(min(5, len(results))) if results[i]]:
            print(f"  [{r.index:>3}] {r.duration_seconds:.2f}s  rate={r.applied_rate_percent:+d}%  "
                  f"atempo={r.applied_atempo_factor:.3f}  {'⚠️' if r.sync_warning else 'OK'}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
