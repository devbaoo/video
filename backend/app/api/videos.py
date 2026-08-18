import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.asset_file import AssetFile
from app.models.enums import AssetType
from app.models.episode import Episode

router = APIRouter()

CHUNK_SIZE = 1024 * 1024
RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


def _resolve_video_asset(
    episode_id: int,
    db: Session,
    asset_type: AssetType = AssetType.RAW_VIDEO,
) -> Path:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == asset_type)
        .order_by(AssetFile.id.desc())
        .first()
    )
    if asset is None:
        raise HTTPException(
            status_code=404,
            detail=f"no {asset_type.value} asset found for episode",
        )

    path = Path(asset.file_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="video file missing on disk")
    return path


@router.get("/episodes/{episode_id}/video")
def get_video(
    episode_id: int,
    request: Request,
    blurred: bool = False,
    burned: bool = False,
    db: Session = Depends(get_db),
) -> Response:
    if burned:
        asset_type = AssetType.BURNED_VIDEO
    elif blurred:
        asset_type = AssetType.BLURRED_VIDEO
    else:
        asset_type = AssetType.RAW_VIDEO
    path = _resolve_video_asset(episode_id, db, asset_type)
    file_size = path.stat().st_size

    # Starlette's FileResponse (pinned version) does not honor Range requests, so it's
    # handled manually here — required for smooth native <video> seeking in the browser
    # instead of the browser downloading the whole file before it can play/seek.
    range_header = request.headers.get("range")
    if range_header is None:
        return FileResponse(path, media_type="video/mp4")

    match = RANGE_RE.match(range_header)
    if not match:
        raise HTTPException(status_code=416, detail="invalid Range header")

    start_str, end_str = match.groups()
    start = int(start_str) if start_str else 0
    end = int(end_str) if end_str else file_size - 1
    end = min(end, file_size - 1)
    if start > end or start >= file_size:
        raise HTTPException(status_code=416, detail="requested range not satisfiable")

    def iter_range():
        with path.open("rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(CHUNK_SIZE, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(end - start + 1),
    }
    return StreamingResponse(iter_range(), status_code=206, media_type="video/mp4", headers=headers)
