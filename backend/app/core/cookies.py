import logging
from pathlib import Path

from app.core.config import get_settings
from app.models.enums import SourcePlatform

logger = logging.getLogger(__name__)


def get_cookie_path(platform: SourcePlatform) -> Path | None:
    p = Path(get_settings().cookies_dir) / f"{platform.value}.txt"
    exists = p.exists()
    logger.info(f"cookie file found: {exists}")
    return p if exists else None
