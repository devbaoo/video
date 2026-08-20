from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.downloaders.url_utils import InvalidUrlError, detect_platform, extract_url, parse_episode_number
from app.models.enums import EpisodeStatus, JobStatus, JobType
from app.models.episode import Episode
from app.models.job import Job
from app.models.project import Project
from app.schemas.auto_pipeline import AutoPipelineStart, AutoPipelineStartResponse
from app.schemas.episode import EpisodeCreate, EpisodeCreateResponse, EpisodeRead
from app.tasks.download_tasks import download_episode_task

router = APIRouter()


@router.post("/projects/{project_id}/episodes", response_model=EpisodeCreateResponse)
def create_episode(
    project_id: int, payload: EpisodeCreate, db: Session = Depends(get_db)
) -> EpisodeCreateResponse:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    source_url = extract_url(payload.source_url)
    try:
        platform = detect_platform(source_url)
    except InvalidUrlError:
        raise HTTPException(status_code=400, detail="invalid or unsupported source_url")

    episode_number = payload.episode_number
    if episode_number is None:
        episode_number = parse_episode_number(source_url)

    episode = Episode(
        project_id=project_id,
        episode_number=episode_number,
        source_url=source_url,
        source_platform=platform,
        status=EpisodeStatus.PENDING,
    )
    db.add(episode)
    db.flush()

    job = Job(episode_id=episode.id, job_type=JobType.DOWNLOAD, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(episode)
    db.refresh(job)

    async_result = download_episode_task.delay(episode.id, job.id)
    job.celery_task_id = async_result.id
    db.commit()

    return EpisodeCreateResponse(episode_id=episode.id, job_id=job.id)


@router.post("/projects/{project_id}/episodes/auto-start", response_model=AutoPipelineStartResponse)
def auto_start_episode(
    project_id: int, payload: AutoPipelineStart, db: Session = Depends(get_db)
) -> AutoPipelineStartResponse:
    from app.tasks.auto_pipeline_task import auto_pipeline_task

    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")

    source_url = extract_url(payload.source_url)
    try:
        platform = detect_platform(source_url)
    except InvalidUrlError:
        raise HTTPException(status_code=400, detail="invalid or unsupported source_url")

    episode_number = payload.episode_number
    if episode_number is None:
        episode_number = parse_episode_number(source_url)

    episode = Episode(
        project_id=project_id,
        episode_number=episode_number,
        source_url=source_url,
        source_platform=platform,
        status=EpisodeStatus.PENDING,
    )
    db.add(episode)
    db.flush()

    job = Job(episode_id=episode.id, job_type=JobType.AUTO_PIPELINE, status=JobStatus.PENDING)
    db.add(job)
    db.commit()
    db.refresh(episode)
    db.refresh(job)

    async_result = auto_pipeline_task.delay(episode.id, payload.config.model_dump(), job.id)
    job.celery_task_id = async_result.id
    db.commit()

    return AutoPipelineStartResponse(episode_id=episode.id, job_id=job.id)


@router.get("/episodes/{episode_id}", response_model=EpisodeRead)
def get_episode(episode_id: int, db: Session = Depends(get_db)) -> Episode:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")
    return episode


@router.get("/projects/{project_id}/episodes", response_model=list[EpisodeRead])
def list_episodes(project_id: int, db: Session = Depends(get_db)) -> list[Episode]:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return db.query(Episode).filter(Episode.project_id == project_id).order_by(Episode.id).all()
