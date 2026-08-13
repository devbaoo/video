import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.db import SessionLocal
from app.models.enums import JobStatus
from app.models.job import Job

router = APIRouter()

TERMINAL_STATUSES = {JobStatus.SUCCESS, JobStatus.FAILED}


@router.websocket("/ws/jobs/{job_id}")
async def ws_job_progress(websocket: WebSocket, job_id: int) -> None:
    await websocket.accept()
    try:
        while True:
            db = SessionLocal()
            try:
                job = db.get(Job, job_id)
                if job is None:
                    await websocket.send_json({"error": "job not found"})
                    break
                await websocket.send_json({
                    "status": job.status.value,
                    "progress_percent": job.progress_percent,
                    "error_message": job.error_message,
                })
                if job.status in TERMINAL_STATUSES:
                    break
            finally:
                db.close()
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        return
    await websocket.close()
