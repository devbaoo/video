from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.tts import tts_cache_repo as repo


@pytest.fixture()
def patched(monkeypatch, tmp_path):
    """Mock edge-tts + ffprobe + storage dir để test thuần logic cache, không gọi network/ffmpeg."""
    synth_instance = MagicMock()

    def _write(text, voice, rate, dest):
        Path(dest).write_bytes(b"fake-audio")  # để Path.exists() = True ở lần gọi sau (cache hit)

    synth_instance.synthesize_sync.side_effect = _write
    synth_cls = MagicMock(return_value=synth_instance)

    monkeypatch.setattr(repo, "EdgeTtsSynthesizer", synth_cls)
    monkeypatch.setattr(repo, "probe_audio_duration", lambda p: 1.23)
    monkeypatch.setattr(repo, "get_episode_dir", lambda episode_id: tmp_path)
    return synth_instance


def test_same_params_second_call_hits_cache(patched, db_session):
    synth_instance = patched

    path1, dur1 = repo.get_or_synthesize("xin chào", "vi-VN-HoaiMyNeural", 0, 1, 1, db_session)
    path2, dur2 = repo.get_or_synthesize("xin chào", "vi-VN-HoaiMyNeural", 0, 1, 1, db_session)

    assert path1 == path2
    assert dur1 == dur2 == 1.23
    # lần 2 dùng cache -> KHÔNG synthesize lại
    assert synth_instance.synthesize_sync.call_count == 1


def test_different_rate_percent_is_cache_miss(patched, db_session):
    synth_instance = patched

    repo.get_or_synthesize("xin chào", "vi-VN-HoaiMyNeural", 0, 1, 1, db_session)
    repo.get_or_synthesize("xin chào", "vi-VN-HoaiMyNeural", 15, 1, 1, db_session)

    # rate_percent khác -> content_hash khác -> cache miss -> synthesize lần nữa
    assert synth_instance.synthesize_sync.call_count == 2


def test_different_text_is_cache_miss(patched, db_session):
    synth_instance = patched

    repo.get_or_synthesize("xin chào", "vi-VN-HoaiMyNeural", 0, 1, 1, db_session)
    repo.get_or_synthesize("tạm biệt", "vi-VN-HoaiMyNeural", 0, 1, 2, db_session)

    assert synth_instance.synthesize_sync.call_count == 2
