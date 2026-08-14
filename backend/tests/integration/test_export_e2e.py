"""Smoke test integration Phase 7 export: mux narration thật (TTS thật, edge-tts) + encode ffmpeg thật.
LLM content/thumbnail generation MOCK (không gọi OpenRouter thật trong test này — coverage LLM thật
đã có ở test_translate_smoke.py / unit test JSON validation của Phase 7, xem phase-7 doc).

@pytest.mark.smoke -> không chạy mặc định. Chạy: `pytest -v -m smoke -k export_e2e`.

Bỏ qua bước blur (Phase 4) + burn (Phase 5) thật để giữ test gọn — dùng RAW_VIDEO trực tiếp làm
video asset tốt nhất, coverage burn/blur đã có ở test riêng của từng Phase (xem phase-7 doc)."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

FIXTURE = Path(__file__).parent.parent / "fixtures" / "tts_sample_vi.srt"
VOICE = "vi-VN-HoaiMyNeural"


def _response(content: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _make_testsrc_clip_with_audio(output_path: Path, duration: float, size: str = "320x240", rate: int = 25) -> None:
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"testsrc=duration={duration}:size={size}:rate={rate}",
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-shortest",
        "-c:v", "libx264", "-c:a", "aac",
        str(output_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def _has_stream(path: Path, codec_type: str) -> bool:
    cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", str(path)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    return any(s.get("codec_type") == codec_type for s in data.get("streams", []))


@pytest.fixture()
def tmp_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.core.storage.get_settings", lambda: SimpleNamespace(storage_dir=str(tmp_path))
    )
    return tmp_path


@pytest.mark.smoke
def test_export_pipeline_real_tts_and_ffmpeg_mocked_llm(tmp_storage, db_session, monkeypatch):
    from app.core.media_probe import probe_video_metadata
    from app.core.storage import get_episode_dir
    from app.models.asset_file import AssetFile
    from app.models.enums import (
        AssetType,
        EpisodeStatus,
        JobStatus,
        JobType,
        SourcePlatform,
        SubtitleLanguage,
        SubtitleSource,
    )
    from app.models.episode import Episode
    from app.models.job import Job
    from app.models.project import Project
    from app.models.subtitle_track import SubtitleTrack
    from app.schemas.export_config import ExportConfig
    from app.services import export_service
    from app.stt.base import parse_srt_segments
    from app.tts.audio_muxer import build_narration_track
    from app.tts.sync_adjuster import sync_line

    project = Project(name="P1")
    db_session.add(project)
    db_session.flush()
    episode = Episode(
        project_id=project.id,
        episode_number=1,
        source_url="https://www.bilibili.com/video/BV1uv411q7Mv",
        source_platform=SourcePlatform.BILIBILI,
        status=EpisodeStatus.READY,
    )
    db_session.add(episode)
    db_session.flush()

    lines = parse_srt_segments(FIXTURE.read_text(encoding="utf-8"))
    video_duration = lines[-1].end_seconds + 2.0
    raw_video_path = tmp_storage / "raw.mp4"
    _make_testsrc_clip_with_audio(raw_video_path, video_duration)
    db_session.add(AssetFile(episode_id=episode.id, asset_type=AssetType.RAW_VIDEO, file_path=str(raw_video_path)))

    srt_path = tmp_storage / "vi.srt"
    srt_path.write_text(FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    db_session.add(
        SubtitleTrack(
            episode_id=episode.id,
            language=SubtitleLanguage.VI,
            source=SubtitleSource.IMPORT,
            file_path=str(srt_path),
        )
    )

    results = []
    for i, line in enumerate(lines):
        next_line = lines[i + 1] if i + 1 < len(lines) else None
        results.append(sync_line(line, next_line, VOICE, episode.id, db_session))

    narration_path = get_episode_dir(episode.id) / "narration.wav"
    build_narration_track(results, video_duration, narration_path)
    db_session.add(
        AssetFile(episode_id=episode.id, asset_type=AssetType.NARRATION_AUDIO, file_path=str(narration_path))
    )

    job = Job(episode_id=episode.id, job_type=JobType.EXPORT, status=JobStatus.PENDING)
    db_session.add(job)
    db_session.commit()

    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        _response(json.dumps({"title": "Tiêu đề test", "description": "Mô tả test."})),
        _response(json.dumps({"style_prompt": "P", "layout_description": "L"})),
    ]
    monkeypatch.setattr(export_service, "get_openrouter_client", lambda: fake_client)

    config = ExportConfig(genre="tình cảm", model="mock-model")
    ok = export_service.run_export(episode.id, config, job.id, db_session)

    assert ok is True
    db_session.refresh(job)
    assert job.status == JobStatus.SUCCESS

    final_asset = (
        db_session.query(AssetFile)
        .filter(AssetFile.episode_id == episode.id, AssetFile.asset_type == AssetType.FINAL_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    assert final_asset is not None
    final_path = Path(final_asset.file_path)
    assert final_path.exists()
    assert final_asset.metadata_json["title"] == "Tiêu đề test"
    assert final_asset.metadata_json["description"] == "Mô tả test."

    assert _has_stream(final_path, "video")
    assert _has_stream(final_path, "audio")
    final_metadata = probe_video_metadata(final_path)
    assert abs(final_metadata.duration_seconds - video_duration) < 1.0

    thumbnail_asset = (
        db_session.query(AssetFile)
        .filter(AssetFile.episode_id == episode.id, AssetFile.asset_type == AssetType.THUMBNAIL_PROMPT)
        .order_by(AssetFile.id.desc())
        .first()
    )
    assert thumbnail_asset is not None
    assert "P" in thumbnail_asset.metadata_json["prompt"]
    assert "L" in thumbnail_asset.metadata_json["prompt"]
    assert "Episode 1" in thumbnail_asset.metadata_json["prompt"]
