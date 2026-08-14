from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.asset_file import AssetFile
from app.models.enums import AssetType
from app.models.episode import Episode
from app.video.frame_extractor import extract_frame_jpeg

router = APIRouter()


@router.get("/episodes/{episode_id}/frame")
def get_frame(episode_id: int, timestamp: float, db: Session = Depends(get_db)) -> Response:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=404, detail="episode not found")

    asset = (
        db.query(AssetFile)
        .filter(AssetFile.episode_id == episode_id, AssetFile.asset_type == AssetType.RAW_VIDEO)
        .order_by(AssetFile.id.desc())
        .first()
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="no RAW_VIDEO asset found for episode — run download first")

    try:
        jpeg_bytes = extract_frame_jpeg(Path(asset.file_path), timestamp)
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

    return Response(content=jpeg_bytes, media_type="image/jpeg")
