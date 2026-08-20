import logging
import time

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

POLL_INTERVAL = 2.0
MAX_POLL_ATTEMPTS = 90

# Xkiro supported sizes — map video aspect ratio to closest standard
_SUPPORTED_SIZES = [
    (1, 1, "1024x1024"),
    (16, 9, "1792x1024"),
    (9, 16, "1024x1792"),
]


def _pick_size(width: int, height: int) -> str:
    if width == 0 or height == 0:
        return "1024x1024"
    ratio = width / height
    best = min(_SUPPORTED_SIZES, key=lambda s: abs(s[0] / s[1] - ratio))
    return best[2]


def generate_thumbnail_image(prompt: str, width: int = 1280, height: int = 720) -> bytes:
    """Generate a thumbnail image via Xkiro image generation API (gpt-image model).

    Returns the raw image bytes (PNG).
    """
    settings = get_settings()
    api_key = settings.openrouter_api_key
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY chưa cấu hình — cần cho Xkiro image generation")

    base_url = settings.openrouter_base_url.rstrip("/")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    size = _pick_size(width, height)
    logger.info(f"Requesting thumbnail: model=gpt-image, size={size}, prompt={prompt[:80]}...")

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            f"{base_url}/images/generations",
            headers=headers,
            json={"model": "gpt-image", "prompt": prompt, "n": 1, "size": size},
        )
        resp.raise_for_status()
        data = resp.json()

    # Synchronous response (no polling needed)
    if data.get("data") and data["data"][0].get("url"):
        return _download_image(data["data"][0]["url"])

    generation_id = data.get("id")
    if not generation_id:
        raise RuntimeError(f"Xkiro image API: response có không có id và không có data URL: {data}")

    logger.info(f"Xkiro image generation started: id={generation_id}, polling...")

    for attempt in range(MAX_POLL_ATTEMPTS):
        time.sleep(POLL_INTERVAL)
        with httpx.Client(timeout=30.0) as client:
            poll_resp = client.get(
                f"{base_url}/images/generations/{generation_id}",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            poll_resp.raise_for_status()
            poll_data = poll_resp.json()

        status = poll_data.get("status", "")
        if status == "failed":
            raise RuntimeError(f"Xkiro image generation failed: {poll_data}")

        image_url = None
        if poll_data.get("data") and poll_data["data"][0].get("url"):
            image_url = poll_data["data"][0]["url"]
        elif poll_data.get("output") and poll_data["output"].get("url"):
            image_url = poll_data["output"]["url"]
        elif poll_data.get("url"):
            image_url = poll_data["url"]

        if image_url:
            logger.info(f"Xkiro image ready after {attempt + 1} polls")
            return _download_image(image_url)

        if status in ("succeeded", "completed", "done"):
            raise RuntimeError(f"Xkiro status={status} nhưng không tìm thấy URL ảnh: {poll_data}")

        logger.debug(f"Poll {attempt + 1}/{MAX_POLL_ATTEMPTS}: status={status}")

    raise RuntimeError(f"Xkiro image generation timeout after {MAX_POLL_ATTEMPTS * POLL_INTERVAL}s")


def _download_image(url: str) -> bytes:
    with httpx.Client(timeout=60.0) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.content
