"""
Safety net decorator for Celery tasks to prevent silent failures.

Ensures that any unexpected exception in a task will ALWAYS set Job.status=FAILED
instead of leaving the job stuck in RUNNING/PENDING state.
"""

import functools
import logging
from datetime import datetime, timezone

from app.core.db import SessionLocal
from app.models.job import Job, JobStatus

logger = logging.getLogger(__name__)


def job_safe_task(func):
    """
    Decorator that wraps Celery tasks to ensure Job.status is ALWAYS updated on failure.

    Usage:
        @celery_app.task(bind=True)
        @job_safe_task
        def my_task(self, episode_id: int, job_id: int, db: Session):
            ...

    The wrapped function MUST accept `job_id` and `db` (Session) as parameters.
    Convention: `job_id` should be the second-to-last positional param, `db` should be last.

    This decorator will:
    - Create a new DB session and inject it as the last argument
    - Catch ANY exception (including unexpected ones)
    - Set Job.status=FAILED with error message before re-raising
    - Always close the DB session in finally block
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        # Extract job_id from kwargs or second-to-last arg (convention in our codebase)
        job_id = kwargs.get("job_id")
        if job_id is None and len(args) >= 2:
            # Celery tasks with bind=True have self as args[0]
            # Our convention: job_id is always passed, usually second-to-last before db
            # Try to find it - typically args[-2] if db would be args[-1]
            # But since we're injecting db, job_id is usually in the middle
            # Better approach: look at func signature
            import inspect
            sig = inspect.signature(func)
            param_names = list(sig.parameters.keys())

            # Find job_id position
            if "job_id" in param_names:
                job_id_idx = param_names.index("job_id")
                if job_id_idx < len(args):
                    job_id = args[job_id_idx]

        if job_id is None:
            logger.error(f"job_safe_task: job_id not found for {func.__name__}, args={args}, kwargs={kwargs}")
            raise ValueError("job_id is required for job_safe_task")

        # Create DB session and inject it
        db = SessionLocal()
        kwargs["db"] = db

        try:
            return func(*args, **kwargs)
        except Exception as e:
            logger.exception(f"Job {job_id} crashed unexpectedly in {func.__name__}")

            # Attempt to update Job status - use a fresh query to avoid stale state
            try:
                job = db.get(Job, job_id)
                if job and job.status not in (JobStatus.SUCCESS, JobStatus.FAILED):
                    job.status = JobStatus.FAILED
                    job.error_message = f"Lỗi không lường trước: {type(e).__name__}: {str(e)}"
                    job.finished_at = datetime.now(timezone.utc)
                    db.commit()
            except Exception as db_error:
                logger.exception(f"Failed to update Job {job_id} status during error handling: {db_error}")
                # Don't let DB errors mask the original exception

            # Re-raise the original exception so Celery can log/retry as configured
            raise
        finally:
            db.close()

    return wrapper
