from app.models.asset_file import AssetFile
from app.models.enums import AssetType, EpisodeStatus, SourcePlatform
from app.models.episode import Episode
from app.models.project import Project


def _make_episode_with_video(db_session, tmp_path, content: bytes = b"0123456789" * 10):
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
    db_session.flush()

    video_path = tmp_path / "raw.mp4"
    video_path.write_bytes(content)

    asset = AssetFile(episode_id=episode.id, asset_type=AssetType.RAW_VIDEO, file_path=str(video_path))
    db_session.add(asset)
    db_session.commit()

    return episode, content


def test_get_video_episode_not_found(client):
    response = client.get("/episodes/999/video")
    assert response.status_code == 404


def test_get_video_no_asset(client, db_session):
    project = Project(name="P1")
    db_session.add(project)
    db_session.flush()
    episode = Episode(
        project_id=project.id,
        source_url="https://www.bilibili.com/video/BV1uv411q7Mv",
        source_platform=SourcePlatform.BILIBILI,
        status=EpisodeStatus.PENDING,
    )
    db_session.add(episode)
    db_session.commit()

    response = client.get(f"/episodes/{episode.id}/video")
    assert response.status_code == 404


def test_get_video_full_content(client, db_session, tmp_path):
    episode, content = _make_episode_with_video(db_session, tmp_path)

    response = client.get(f"/episodes/{episode.id}/video")

    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"] == "video/mp4"


def test_get_video_range_request_returns_206(client, db_session, tmp_path):
    episode, content = _make_episode_with_video(db_session, tmp_path)

    response = client.get(f"/episodes/{episode.id}/video", headers={"Range": "bytes=0-9"})

    assert response.status_code == 206
    assert response.content == content[0:10]
    assert response.headers["content-range"] == f"bytes 0-9/{len(content)}"
