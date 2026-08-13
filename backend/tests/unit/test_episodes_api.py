from app.models.enums import EpisodeStatus, JobStatus, JobType, SourcePlatform
from app.models.episode import Episode
from app.models.job import Job
from app.models.project import Project


def test_list_episodes_project_not_found(client):
    response = client.get("/projects/999/episodes")
    assert response.status_code == 404


def test_list_episodes_empty(client, db_session):
    project = Project(name="P1")
    db_session.add(project)
    db_session.commit()

    response = client.get(f"/projects/{project.id}/episodes")

    assert response.status_code == 200
    assert response.json() == []


def test_list_episodes_includes_jobs(client, db_session):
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
    db_session.flush()

    job = Job(episode_id=episode.id, job_type=JobType.DOWNLOAD, status=JobStatus.RUNNING, progress_percent=42.0)
    db_session.add(job)
    db_session.commit()

    response = client.get(f"/projects/{project.id}/episodes")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["id"] == episode.id
    assert len(body[0]["jobs"]) == 1
    assert body[0]["jobs"][0]["status"] == "running"
    assert body[0]["jobs"][0]["progress_percent"] == 42.0
