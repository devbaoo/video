import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.export.thumbnail_prompt_generator import get_or_create_thumbnail_prompt
from app.models.enums import EpisodeStatus, SourcePlatform
from app.models.episode import Episode
from app.models.project import Project


def _response(content: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _make_episode(db_session, project: Project, episode_number: int) -> Episode:
    episode = Episode(
        project_id=project.id,
        episode_number=episode_number,
        source_url="https://www.bilibili.com/video/BV1uv411q7Mv",
        source_platform=SourcePlatform.BILIBILI,
        status=EpisodeStatus.READY,
    )
    db_session.add(episode)
    db_session.commit()
    return episode


def test_first_episode_creates_template_and_calls_llm_once(db_session):
    project = Project(name="P1")
    db_session.add(project)
    db_session.flush()
    episode = _make_episode(db_session, project, 1)

    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        _response(json.dumps({"style_prompt": "P", "layout_description": "L"})),
    ]

    prompt = get_or_create_thumbnail_prompt(episode.id, "kiếm hiệp", "bối cảnh", "mock-model", fake_client, db_session)

    assert fake_client.chat.completions.create.call_count == 1
    assert "P" in prompt
    assert "L" in prompt
    assert "Episode 1" in prompt


def test_second_episode_same_project_reuses_template_without_llm_call(db_session):
    project = Project(name="P1")
    db_session.add(project)
    db_session.flush()
    episode1 = _make_episode(db_session, project, 1)
    episode2 = _make_episode(db_session, project, 2)

    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        _response(json.dumps({"style_prompt": "P", "layout_description": "L"})),
    ]

    prompt1 = get_or_create_thumbnail_prompt(
        episode1.id, "kiếm hiệp", "bối cảnh", "mock-model", fake_client, db_session
    )
    assert fake_client.chat.completions.create.call_count == 1

    prompt2 = get_or_create_thumbnail_prompt(
        episode2.id, "kiếm hiệp", "bối cảnh", "mock-model", fake_client, db_session
    )

    assert fake_client.chat.completions.create.call_count == 1
    assert "P" in prompt2
    assert "L" in prompt2
    assert "Episode 2" in prompt2
    assert prompt1.replace("Episode 1", "") == prompt2.replace("Episode 2", "")
