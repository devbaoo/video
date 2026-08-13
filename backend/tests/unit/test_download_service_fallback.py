from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.core.media_probe import VideoMetadata
from app.downloaders.base import DownloadError, DownloadResult
from app.models.enums import EpisodeStatus, JobStatus, JobType, SourcePlatform
from app.models.episode import Episode
from app.models.job import Job
from app.models.project import Project
from app.services import download_service


def _make_episode_and_job(db_session):
    project = Project(name="proj")
    db_session.add(project)
    db_session.flush()

    episode = Episode(
        project_id=project.id,
        source_url="https://www.bilibili.com/video/BV1xx",
        source_platform=SourcePlatform.BILIBILI,
        status=EpisodeStatus.PENDING,
    )
    db_session.add(episode)
    db_session.flush()

    job = Job(episode_id=episode.id, job_type=JobType.DOWNLOAD, status=JobStatus.PENDING)
    db_session.add(job)
    db_session.commit()
    return episode, job


def _mock_adapter(name, outcome):
    adapter = MagicMock()
    adapter.name = name
    if isinstance(outcome, Exception):
        adapter.download.side_effect = outcome
    else:
        adapter.download.return_value = outcome
    return adapter


FAKE_METADATA = VideoMetadata(duration_seconds=10.0, width=1920, height=1080, video_codec="h264")


def test_fallback_third_adapter_succeeds(db_session, monkeypatch):
    episode, job = _make_episode_and_job(db_session)

    success_result = DownloadResult(file_path=Path("fake.mp4"), title="t", adapter_name="adapter3")
    adapters = [
        _mock_adapter("adapter1", DownloadError("adapter1", "boom1")),
        _mock_adapter("adapter2", DownloadError("adapter2", "boom2")),
        _mock_adapter("adapter3", success_result),
    ]
    monkeypatch.setattr(download_service.DownloaderFactory, "get_chain", lambda platform: adapters)
    monkeypatch.setattr(download_service, "probe_video_metadata", lambda path: FAKE_METADATA)
    monkeypatch.setattr(download_service, "get_episode_dir", lambda episode_id: Path("."))

    outcome = download_service.download_episode(episode.id, job.id, db_session)

    assert adapters[0].download.call_count == 1
    assert adapters[1].download.call_count == 1
    assert adapters[2].download.call_count == 1
    assert outcome.success is True
    db_session.refresh(job)
    db_session.refresh(episode)
    assert job.status == JobStatus.SUCCESS
    assert episode.status == EpisodeStatus.READY
    asset_files = episode.asset_files
    assert len(asset_files) == 1
    assert asset_files[0].metadata_json["adapter_used"] == "adapter3"


def test_fallback_all_adapters_fail(db_session, monkeypatch):
    episode, job = _make_episode_and_job(db_session)

    adapters = [
        _mock_adapter("adapter1", DownloadError("adapter1", "boom1")),
        _mock_adapter("adapter2", DownloadError("adapter2", "boom2")),
        _mock_adapter("adapter3", DownloadError("adapter3", "boom3")),
    ]
    monkeypatch.setattr(download_service.DownloaderFactory, "get_chain", lambda platform: adapters)
    monkeypatch.setattr(download_service, "get_episode_dir", lambda episode_id: Path("."))

    outcome = download_service.download_episode(episode.id, job.id, db_session)

    assert outcome.success is False
    db_session.refresh(job)
    db_session.refresh(episode)
    assert job.status == JobStatus.FAILED
    assert episode.status == EpisodeStatus.FAILED
    assert "adapter1: boom1" in job.error_message
    assert "adapter2: boom2" in job.error_message
    assert "adapter3: boom3" in job.error_message


def test_fallback_first_adapter_succeeds_others_not_called(db_session, monkeypatch):
    episode, job = _make_episode_and_job(db_session)

    success_result = DownloadResult(file_path=Path("fake.mp4"), title="t", adapter_name="adapter1")
    adapters = [
        _mock_adapter("adapter1", success_result),
        _mock_adapter("adapter2", DownloadError("adapter2", "should not be called")),
        _mock_adapter("adapter3", DownloadError("adapter3", "should not be called")),
    ]
    monkeypatch.setattr(download_service.DownloaderFactory, "get_chain", lambda platform: adapters)
    monkeypatch.setattr(download_service, "probe_video_metadata", lambda path: FAKE_METADATA)
    monkeypatch.setattr(download_service, "get_episode_dir", lambda episode_id: Path("."))

    outcome = download_service.download_episode(episode.id, job.id, db_session)

    assert outcome.success is True
    assert adapters[0].download.call_count == 1
    assert adapters[1].download.call_count == 0
    assert adapters[2].download.call_count == 0
