import pytest

from app.export.exporter import pick_best_video_asset
from app.models.asset_file import AssetFile
from app.models.enums import AssetType, EpisodeStatus, SourcePlatform
from app.models.episode import Episode
from app.models.project import Project


def _make_episode(db_session) -> Episode:
    project = Project(name="P1")
    db_session.add(project)
    db_session.flush()

    episode = Episode(
        project_id=project.id,
        source_url="https://www.bilibili.com/video/BV1uv411q7Mv",
        source_platform=SourcePlatform.BILIBILI,
        status=EpisodeStatus.READY,
    )
    db_session.add(episode)
    db_session.commit()
    return episode


def _add_asset(db_session, episode_id: int, asset_type: AssetType) -> None:
    db_session.add(AssetFile(episode_id=episode_id, asset_type=asset_type, file_path=f"/tmp/{asset_type.value}.mp4"))
    db_session.commit()


def test_only_raw_video_returns_raw(db_session):
    episode = _make_episode(db_session)
    _add_asset(db_session, episode.id, AssetType.RAW_VIDEO)

    asset = pick_best_video_asset(db_session, episode.id)

    assert asset.asset_type == AssetType.RAW_VIDEO


def test_raw_and_blurred_returns_blurred(db_session):
    episode = _make_episode(db_session)
    _add_asset(db_session, episode.id, AssetType.RAW_VIDEO)
    _add_asset(db_session, episode.id, AssetType.BLURRED_VIDEO)

    asset = pick_best_video_asset(db_session, episode.id)

    assert asset.asset_type == AssetType.BLURRED_VIDEO


def test_all_three_returns_burned(db_session):
    episode = _make_episode(db_session)
    _add_asset(db_session, episode.id, AssetType.RAW_VIDEO)
    _add_asset(db_session, episode.id, AssetType.BLURRED_VIDEO)
    _add_asset(db_session, episode.id, AssetType.BURNED_VIDEO)

    asset = pick_best_video_asset(db_session, episode.id)

    assert asset.asset_type == AssetType.BURNED_VIDEO


def test_no_asset_raises_runtime_error(db_session):
    episode = _make_episode(db_session)

    with pytest.raises(RuntimeError):
        pick_best_video_asset(db_session, episode.id)
