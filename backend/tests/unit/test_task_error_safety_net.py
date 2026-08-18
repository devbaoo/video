"""
Test job_safe_task decorator to ensure Celery tasks NEVER fail silently.

Any unexpected exception should:
1. Set Job.status = FAILED
2. Set Job.error_message with useful info
3. Set Job.finished_at
4. Re-raise the exception (so Celery can log it)
"""

import pytest
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.models.episode import Episode
from app.models.job import Job, JobStatus, JobType
from app.models.project import Project
from app.tasks.safety import job_safe_task


def test_job_safe_task_unexpected_error_sets_job_failed(db_session: Session, mocker):
    """
    When a task crashes with an unexpected exception,
    job_safe_task should set Job.status=FAILED instead of leaving it stuck in RUNNING.
    """
    # Mock SessionLocal to return the test fixture session
    mocker.patch("app.tasks.safety.SessionLocal", return_value=db_session)

    # Setup: create a project, episode, and job in RUNNING state
    project = Project(name="Test Project")
    db_session.add(project)
    db_session.flush()

    episode = Episode(
        project_id=project.id,
        source_url="https://example.com/video",
        source_platform="bilibili",
        status="pending"
    )
    db_session.add(episode)
    db_session.flush()

    job = Job(
        episode_id=episode.id,
        job_type=JobType.DOWNLOAD,
        status=JobStatus.RUNNING,
        progress_percent=0,
    )
    db_session.add(job)
    db_session.commit()

    job_id = job.id  # Save ID before task runs

    # Define a task that crashes unexpectedly
    @job_safe_task
    def crash_task(episode_id: int, job_id: int, db: Session):
        # Simulate unexpected error (e.g., divide by zero, KeyError, etc.)
        raise RuntimeError("Simulated unexpected crash")

    # Execute the task - it should raise but also update Job
    with pytest.raises(RuntimeError, match="Simulated unexpected crash"):
        crash_task(episode_id=episode.id, job_id=job_id)

    # Verify: Job should be marked FAILED (query fresh from DB)
    updated_job = db_session.get(Job, job_id)
    assert updated_job.status == JobStatus.FAILED
    assert "Lỗi không lường trước" in updated_job.error_message
    assert "RuntimeError" in updated_job.error_message
    assert "Simulated unexpected crash" in updated_job.error_message
    assert updated_job.finished_at is not None


def test_job_safe_task_does_not_overwrite_already_failed_job(db_session: Session, mocker):
    """
    If a service already set Job.status=FAILED with a detailed message,
    job_safe_task should NOT overwrite it with a generic "unexpected error" message.
    """
    mocker.patch("app.tasks.safety.SessionLocal", return_value=db_session)

    project = Project(name="Test Project")
    db_session.add(project)
    db_session.flush()

    episode = Episode(
        project_id=project.id,
        source_url="https://example.com/video",
        source_platform="bilibili",
        status="pending"
    )
    db_session.add(episode)
    db_session.flush()

    job = Job(
        episode_id=episode.id,
        job_type=JobType.DOWNLOAD,
        status=JobStatus.RUNNING,
        progress_percent=0,
    )
    db_session.add(job)
    db_session.commit()

    original_error_msg = "Specific error from service layer"

    @job_safe_task
    def task_that_sets_failed_before_crash(episode_id: int, job_id: int, db: Session):
        # Service sets detailed error message
        job_obj = db.get(Job, job_id)
        job_obj.status = JobStatus.FAILED
        job_obj.error_message = original_error_msg
        job_obj.finished_at = datetime.now(timezone.utc)
        db.commit()
        # Then crashes (e.g., cleanup code fails)
        raise ValueError("Crash during cleanup")

    with pytest.raises(ValueError):
        task_that_sets_failed_before_crash(episode_id=episode.id, job_id=job.id)

    # Verify: original detailed message is preserved, NOT overwritten
    updated_job = db_session.get(Job, job.id)
    assert updated_job.status == JobStatus.FAILED
    assert updated_job.error_message == original_error_msg
    assert "Lỗi không lường trước" not in updated_job.error_message


def test_job_safe_task_does_not_overwrite_success(db_session: Session, mocker):
    """
    If a service already set Job.status=SUCCESS,
    job_safe_task should NOT change it to FAILED even if an exception occurs after.
    (This shouldn't happen in practice, but guards against edge cases.)
    """
    mocker.patch("app.tasks.safety.SessionLocal", return_value=db_session)

    project = Project(name="Test Project")
    db_session.add(project)
    db_session.flush()

    episode = Episode(
        project_id=project.id,
        source_url="https://example.com/video",
        source_platform="bilibili",
        status="pending"
    )
    db_session.add(episode)
    db_session.flush()

    job = Job(
        episode_id=episode.id,
        job_type=JobType.DOWNLOAD,
        status=JobStatus.RUNNING,
        progress_percent=0,
    )
    db_session.add(job)
    db_session.commit()

    @job_safe_task
    def task_that_succeeds_then_crashes(episode_id: int, job_id: int, db: Session):
        job_obj = db.get(Job, job_id)
        job_obj.status = JobStatus.SUCCESS
        job_obj.finished_at = datetime.now(timezone.utc)
        db.commit()
        # Then crashes (e.g., post-success logging fails)
        raise IOError("Post-success crash")

    with pytest.raises(IOError):
        task_that_succeeds_then_crashes(episode_id=episode.id, job_id=job.id)

    # Verify: Job remains SUCCESS
    updated_job = db_session.get(Job, job.id)
    assert updated_job.status == JobStatus.SUCCESS


def test_job_safe_task_closes_db_session_even_on_error(mocker):
    """
    Ensure the decorator closes the DB session even when an exception occurs.
    This prevents connection leaks.
    """
    # Create a mock SessionLocal that returns a mock session
    mock_session = mocker.MagicMock(spec=Session)
    mocker.patch("app.tasks.safety.SessionLocal", return_value=mock_session)

    # Mock db.get to return a mock job
    mock_job = mocker.MagicMock()
    mock_job.status = JobStatus.RUNNING
    mock_session.get.return_value = mock_job

    @job_safe_task
    def crashing_task(job_id: int, db: Session):
        raise KeyError("Test error")

    # Execute task
    with pytest.raises(KeyError):
        crashing_task(job_id=123)

    # Verify: db.close() was called
    mock_session.close.assert_called_once()


def test_job_safe_task_re_raises_exception(db_session: Session, mocker):
    """
    The decorator should re-raise the original exception after updating Job,
    so Celery can log it and handle retries according to its own config.
    """
    mocker.patch("app.tasks.safety.SessionLocal", return_value=db_session)

    project = Project(name="Test Project")
    db_session.add(project)
    db_session.flush()

    episode = Episode(
        project_id=project.id,
        source_url="https://example.com/video",
        source_platform="bilibili",
        status="pending"
    )
    db_session.add(episode)
    db_session.flush()

    job = Job(
        episode_id=episode.id,
        job_type=JobType.DOWNLOAD,
        status=JobStatus.RUNNING,
        progress_percent=0,
    )
    db_session.add(job)
    db_session.commit()

    class CustomException(Exception):
        pass

    @job_safe_task
    def task_with_custom_error(episode_id: int, job_id: int, db: Session):
        raise CustomException("Custom error message")

    # The decorator should NOT swallow the exception
    with pytest.raises(CustomException, match="Custom error message"):
        task_with_custom_error(episode_id=episode.id, job_id=job.id)
