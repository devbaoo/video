from pathlib import Path

from app.core.config import get_settings


def get_episode_dir(episode_id: int) -> Path:
    d = Path(get_settings().storage_dir) / str(episode_id)
    d.mkdir(parents=True, exist_ok=True)
    return d
