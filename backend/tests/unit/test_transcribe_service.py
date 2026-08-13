from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.models.asset_file import AssetFile
from app.models.enums import AssetType, EpisodeStatus, JobStatus, JobType, SourcePlatform, SubtitleSource
from app.models.episode import Episode
from app.models.job import Job
from app.models.project import Project
from app.models.subtitle_track import SubtitleTrack
from app.services import transcribe_service
from app.stt.base import TranscriptionError, TranscriptionResult, TranscriptionSegment
from app.stt.faster_whisper_transcriber import FasterWhisperTranscriber


def _make_episode_and_job(db_session, video_path: Path):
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

    db_session.add(
        AssetFile(episode_id=episode.id, asset_type=AssetType.RAW_VIDEO, file_path=str(video_path))
    )
    job = Job(episode_id=episode.id, job_type=JobType.TRANSCRIBE, status=JobStatus.PENDING)
    db_session.add(job)
    db_session.commit()
    return episode, job


def _fake_result(text="你好"):
    return TranscriptionResult(
        segments=[TranscriptionSegment(index=1, start_seconds=0.0, end_seconds=1.0, text=text)],
        language="zh",
    )


def test_transcribe_episode_success_creates_subtitle_track(db_session, monkeypatch, tmp_path):
    video_path = tmp_path / "raw.mp4"
    video_path.write_bytes(b"fake")
    episode, job = _make_episode_and_job(db_session, video_path)

    monkeypatch.setattr(transcribe_service, "get_episode_dir", lambda episode_id: tmp_path)
    monkeypatch.setattr(transcribe_service, "extract_audio", lambda video_path, dest: dest)

    fake_transcriber = MagicMock()
    fake_transcriber.name = "fake"
    fake_transcriber.transcribe.return_value = _fake_result()
    monkeypatch.setattr(transcribe_service, "_pick_transcriber", lambda: fake_transcriber)

    result = transcribe_service.transcribe_episode(episode.id, job.id, db_session)

    assert result is True
    db_session.refresh(job)
    assert job.status == JobStatus.SUCCESS
    assert job.progress_percent == 100.0

    tracks = db_session.query(SubtitleTrack).filter(SubtitleTrack.episode_id == episode.id).all()
    assert len(tracks) == 1
    assert tracks[0].source == SubtitleSource.ASR
    assert Path(tracks[0].file_path).exists()


def test_transcribe_episode_falls_back_to_cpu_on_cuda_error(db_session, monkeypatch, tmp_path):
    video_path = tmp_path / "raw.mp4"
    video_path.write_bytes(b"fake")
    episode, job = _make_episode_and_job(db_session, video_path)

    monkeypatch.setattr(transcribe_service, "get_episode_dir", lambda episode_id: tmp_path)
    monkeypatch.setattr(transcribe_service, "extract_audio", lambda video_path, dest: dest)
    monkeypatch.setattr(transcribe_service, "detect_device", lambda: ("cuda", "float16"))
    monkeypatch.setattr(transcribe_service, "_pick_transcriber", lambda: FasterWhisperTranscriber())

    mock_transcribe = MagicMock(
        side_effect=[
            TranscriptionError("faster-whisper", "CUDA out of memory"),
            _fake_result(),
        ]
    )
    monkeypatch.setattr(FasterWhisperTranscriber, "transcribe", mock_transcribe)

    result = transcribe_service.transcribe_episode(episode.id, job.id, db_session)

    assert result is True
    assert mock_transcribe.call_count == 2
    db_session.refresh(job)
    assert job.status == JobStatus.SUCCESS


def test_transcribe_episode_fails_when_both_gpu_and_cpu_fail(db_session, monkeypatch, tmp_path):
    video_path = tmp_path / "raw.mp4"
    video_path.write_bytes(b"fake")
    episode, job = _make_episode_and_job(db_session, video_path)

    monkeypatch.setattr(transcribe_service, "get_episode_dir", lambda episode_id: tmp_path)
    monkeypatch.setattr(transcribe_service, "extract_audio", lambda video_path, dest: dest)
    monkeypatch.setattr(transcribe_service, "detect_device", lambda: ("cuda", "float16"))
    monkeypatch.setattr(transcribe_service, "_pick_transcriber", lambda: FasterWhisperTranscriber())

    mock_transcribe = MagicMock(
        side_effect=[
            TranscriptionError("faster-whisper", "CUDA out of memory"),
            TranscriptionError("faster-whisper", "CUDA out of memory on cpu retry too"),
        ]
    )
    monkeypatch.setattr(FasterWhisperTranscriber, "transcribe", mock_transcribe)

    result = transcribe_service.transcribe_episode(episode.id, job.id, db_session)

    assert result is False
    assert mock_transcribe.call_count == 2
    db_session.refresh(job)
    assert job.status == JobStatus.FAILED
    assert "cpu retry too" in job.error_message


VALID_SRT = "1\n00:00:00,000 --> 00:00:01,000\n你好\n"
INVALID_SRT = "this is not a valid srt file at all"


def test_import_subtitle_valid_creates_track(db_session, monkeypatch, tmp_path):
    episode, _ = _make_episode_and_job(db_session, tmp_path / "raw.mp4")
    monkeypatch.setattr(transcribe_service, "get_episode_dir", lambda episode_id: tmp_path)

    track = transcribe_service.import_subtitle(episode.id, VALID_SRT.encode("utf-8"), db_session)

    assert track.source == SubtitleSource.IMPORT
    assert Path(track.file_path).exists()


def test_import_subtitle_invalid_raises_and_creates_nothing(db_session, monkeypatch, tmp_path):
    episode, _ = _make_episode_and_job(db_session, tmp_path / "raw.mp4")
    monkeypatch.setattr(transcribe_service, "get_episode_dir", lambda episode_id: tmp_path)

    with pytest.raises(ValueError):
        transcribe_service.import_subtitle(episode.id, INVALID_SRT.encode("utf-8"), db_session)

    tracks = db_session.query(SubtitleTrack).filter(SubtitleTrack.episode_id == episode.id).all()
    assert len(tracks) == 0
