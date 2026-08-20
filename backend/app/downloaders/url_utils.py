import re
from urllib.parse import parse_qs, urlparse

from app.models.enums import SourcePlatform

BILIBILI_PATTERNS = [
    re.compile(r"bilibili\.com/video/", re.IGNORECASE),
    re.compile(r"https?://b23\.tv/", re.IGNORECASE),
]
DOUYIN_PATTERNS = [
    re.compile(r"douyin\.com/video/", re.IGNORECASE),
    re.compile(r"https?://v\.douyin\.com/", re.IGNORECASE),
]

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


class InvalidUrlError(ValueError):
    pass


def extract_url(text: str) -> str:
    """Extract the first URL from a share-text blob; returns text unchanged if no URL found."""
    text = text.strip()
    m = _URL_RE.search(text)
    if m:
        return m.group(0).rstrip(".,;!?\"'")
    return text


def detect_platform(url: str) -> SourcePlatform:
    if any(p.search(url) for p in BILIBILI_PATTERNS):
        return SourcePlatform.BILIBILI
    if any(p.search(url) for p in DOUYIN_PATTERNS):
        return SourcePlatform.DOUYIN
    raise InvalidUrlError(url)


def parse_episode_number(url: str) -> int | None:
    """Extract episode/part number from URL if present.

    Bilibili multi-part videos use ?p=N (e.g. bilibili.com/video/BV1xxx/?p=3).
    """
    try:
        qs = parse_qs(urlparse(url).query)
        p = qs.get("p", [None])[0]
        if p and p.isdigit():
            return int(p)
    except Exception:
        pass
    return None
