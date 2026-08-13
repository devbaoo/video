import pytest

from app.downloaders.url_utils import InvalidUrlError, detect_platform
from app.models.enums import SourcePlatform


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://www.bilibili.com/video/BV1xx411c7mD", SourcePlatform.BILIBILI),
        ("https://bilibili.com/video/BV1xx411c7mD", SourcePlatform.BILIBILI),
        ("https://b23.tv/BV1xx411c7mD", SourcePlatform.BILIBILI),
        ("https://www.douyin.com/video/7123456789012345678", SourcePlatform.DOUYIN),
        ("https://v.douyin.com/abcdefg/", SourcePlatform.DOUYIN),
    ],
)
def test_detect_platform_valid(url, expected):
    assert detect_platform(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abc",
        "not a url",
        "https://example.com/video/123",
    ],
)
def test_detect_platform_invalid_raises(url):
    with pytest.raises(InvalidUrlError):
        detect_platform(url)
