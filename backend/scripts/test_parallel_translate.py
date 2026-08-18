"""Đo thời gian parallel translation. Xóa cache (nếu --clear-cache) rồi chạy lại để thấy tốc độ thật.

Chạy:
    cd backend
    PYTHONUTF8=1 .venv/Scripts/python.exe scripts/test_parallel_translate.py [--clear-cache]

Nếu không --clear-cache: chỉ kiểm tra cache hits (nhanh, không tốn API).
Nếu --clear-cache: xóa toàn bộ TranslationCache rồi dịch lại 406 dòng qua API (tốn tiền).
"""
import io
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

CLEAR_CACHE = "--clear-cache" in sys.argv

SOURCE_SRT = Path(__file__).resolve().parent.parent / "data/storage/2/subtitle_zh_asr.srt"
EPISODE_ID = 2

from openai import OpenAI

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models.translation_cache import TranslationCache
from app.stt.base import parse_srt_segments
from app.translation.translator import SrtTranslator


def main() -> None:
    settings = get_settings()
    print(f"Source SRT: {SOURCE_SRT}")

    lines = parse_srt_segments(SOURCE_SRT.read_text(encoding="utf-8"))
    print(f"Lines: {len(lines)}")
    print(f"Model: {settings.openrouter_base_url} / qwen/qwen3.8-max")
    print(f"Parallel workers: {settings.translation_parallel_workers}")

    db = SessionLocal()
    try:
        if CLEAR_CACHE:
            deleted = db.query(TranslationCache).delete()
            db.commit()
            print(f"Cleared {deleted} cache entries.")
        else:
            count = db.query(TranslationCache).count()
            print(f"Cache has {count} entries (no --clear-cache, will use hits).")

        client = OpenAI(
            base_url="https://api.xkiro.com/v1",
            api_key=settings.openrouter_api_key or "sk-xt-dd7611daee5005a7dfc1b3a33e16aca60a60f33d928e8832",
        )
        translator = SrtTranslator(client, "qwen/qwen3.8-max", "neutral")

        print("\nRunning translation...")
        t0 = time.perf_counter()
        result = translator.translate_lines(lines, db)
        elapsed = time.perf_counter() - t0

        print(f"\n=== RESULTS ===")
        print(f"Lines translated: {len(result)}/{len(lines)}")
        print(f"Time: {elapsed:.2f}s")
        print(f"Throughput: {len(result)/elapsed:.1f} lines/s")

        # Spot-check: count Chinese leaks in output
        import re
        CHINESE_RE = re.compile(r"[一-鿿]")
        leaks = [idx for idx, text in result.items() if CHINESE_RE.search(text)]
        print(f"Chinese leaks: {len(leaks)}")
        if leaks:
            for idx in leaks[:5]:
                print(f"  [{idx}] {result[idx]}")

        # Print first/last 3 for quality check
        idxs = sorted(result.keys())
        for idx in idxs[:3] + idxs[-3:]:
            print(f"  [{idx}] {result[idx]}")

    finally:
        db.close()


if __name__ == "__main__":
    main()
