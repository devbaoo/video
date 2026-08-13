from pathlib import Path
from unittest.mock import MagicMock

from app.models.enums import EpisodeStatus, SourcePlatform, SubtitleLanguage, SubtitleSource
from app.models.episode import Episode
from app.models.project import Project
from app.models.subtitle_track import SubtitleTrack

SRT_CONTENT = (
    "1\n00:00:00,000 --> 00:00:01,500\n你好\n\n"
    "2\n00:00:01,500 --> 00:00:03,200\n谢谢\n\n"
    "3\n00:00:03,200 --> 00:00:05,000\n再见\n"
)


def _make_track(db_session, tmp_path: Path) -> SubtitleTrack:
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
    srt_path.write_text(SRT_CONTENT, encoding="utf-8")
    track = SubtitleTrack(
        episode_id=episode.id, language=SubtitleLanguage.ZH, source=SubtitleSource.ASR, file_path=str(srt_path)
    )
    db_session.add(track)
    db_session.commit()
    db_session.refresh(track)
    return track


def test_list_subtitle_lines_track_not_found(client):
    response = client.get("/subtitles/999/lines")
    assert response.status_code == 404


def test_list_subtitle_lines_returns_parsed_lines(client, db_session, tmp_path):
    track = _make_track(db_session, tmp_path)

    response = client.get(f"/subtitles/{track.id}/lines")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 3
    assert body[0] == {"index": 1, "start_seconds": 0.0, "end_seconds": 1.5, "text": "你好"}
    assert body[2]["text"] == "再见"


def test_patch_subtitle_line_updates_only_target_line(client, db_session, tmp_path):
    track = _make_track(db_session, tmp_path)

    response = client.patch(f"/subtitles/{track.id}/lines/2", json={"text": "cảm ơn nhé"})

    assert response.status_code == 200
    assert response.json() == {"index": 2, "start_seconds": 1.5, "end_seconds": 3.2, "text": "cảm ơn nhé"}

    updated_content = Path(track.file_path).read_text(encoding="utf-8")
    from app.stt.base import parse_srt_segments

    segments = parse_srt_segments(updated_content)
    assert [s.text for s in segments] == ["你好", "cảm ơn nhé", "再见"]
    assert [s.index for s in segments] == [1, 2, 3]
    assert [s.start_seconds for s in segments] == [0.0, 1.5, 3.2]
    assert [s.end_seconds for s in segments] == [1.5, 3.2, 5.0]


def test_patch_subtitle_line_not_found(client, db_session, tmp_path):
    track = _make_track(db_session, tmp_path)

    response = client.patch(f"/subtitles/{track.id}/lines/999", json={"text": "x"})

    assert response.status_code == 404


def test_patch_subtitle_line_does_not_call_llm(client, db_session, tmp_path, monkeypatch):
    track = _make_track(db_session, tmp_path)

    fake_client = MagicMock()
    monkeypatch.setattr("app.translation.openrouter_client.get_openrouter_client", lambda: fake_client)

    response = client.patch(f"/subtitles/{track.id}/lines/1", json={"text": "chào"})

    assert response.status_code == 200
    fake_client.chat.completions.create.assert_not_called()
