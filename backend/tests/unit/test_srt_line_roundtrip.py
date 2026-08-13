import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.models.enums import EpisodeStatus, JobStatus, JobType, SourcePlatform, SubtitleLanguage, SubtitleSource
from app.models.episode import Episode
from app.models.job import Job
from app.models.project import Project
from app.models.subtitle_track import SubtitleTrack
from app.services import translate_service
from app.stt.base import parse_srt_segments

SOURCE_SRT = (
    "1\n00:00:00,000 --> 00:00:01,500\n你好\n\n"
    "2\n00:00:01,500 --> 00:00:03,200\n谢谢\n\n"
    "3\n00:00:03,200 --> 00:00:05,000\n再见\n"
)


def _fake_response(translations: list[str]):
    content = json.dumps({"translations": translations})
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _make_source_track(db_session, tmp_path: Path) -> tuple[Episode, SubtitleTrack, Job]:
    project = Project(name="proj")
    db_session.add(project)
    db_session.flush()

    episode = Episode(
        project_id=project.id,
        source_url="https://www.bilibili.com/video/BV1xx",
        source_platform=SourcePlatform.BILIBILI,
        status=EpisodeStatus.READY,
    )
    db_session.add(episode)
    db_session.flush()

    srt_path = tmp_path / "subtitle_zh_asr.srt"
    srt_path.write_text(SOURCE_SRT, encoding="utf-8")
    source_track = SubtitleTrack(
        episode_id=episode.id, language=SubtitleLanguage.ZH, source=SubtitleSource.ASR, file_path=str(srt_path)
    )
    db_session.add(source_track)

    job = Job(episode_id=episode.id, job_type=JobType.TRANSLATE, status=JobStatus.PENDING)
    db_session.add(job)
    db_session.commit()
    return episode, source_track, job


def test_translate_preserves_index_and_timestamps(db_session, monkeypatch, tmp_path):
    episode, source_track, job = _make_source_track(db_session, tmp_path)
    monkeypatch.setattr(translate_service, "get_episode_dir", lambda episode_id: tmp_path)

    fake_client = MagicMock()
    fake_client.chat.completions.create.return_value = _fake_response(["Xin chào", "Cảm ơn", "Tạm biệt"])
    monkeypatch.setattr(translate_service, "get_openrouter_client", lambda: fake_client)

    result_track = translate_service.translate_subtitle_track(
        source_track.id, tone="neutral", model="mock-model", target_language="vi", db=db_session, job_id=job.id
    )

    assert result_track is not None
    assert result_track.source == SubtitleSource.TRANSLATED
    assert result_track.language == SubtitleLanguage.VI

    original_segments = parse_srt_segments(SOURCE_SRT)
    translated_segments = parse_srt_segments(Path(result_track.file_path).read_text(encoding="utf-8"))

    assert [s.index for s in translated_segments] == [s.index for s in original_segments]
    assert [s.start_seconds for s in translated_segments] == [s.start_seconds for s in original_segments]
    assert [s.end_seconds for s in translated_segments] == [s.end_seconds for s in original_segments]
    assert [s.text for s in translated_segments] == ["Xin chào", "Cảm ơn", "Tạm biệt"]

    db_session.refresh(job)
    assert job.status == JobStatus.SUCCESS
