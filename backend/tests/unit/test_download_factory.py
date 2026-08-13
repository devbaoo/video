from app.downloaders.bbdown_adapter import BBDownAdapter
from app.downloaders.douyin_downloader_adapter import DouyinDownloaderAdapter
from app.downloaders.douyin_tiktok_api_adapter import DouyinTikTokApiAdapter
from app.downloaders.factory import DownloaderFactory
from app.downloaders.ytdlp_adapter import YtDlpAdapter
from app.models.enums import SourcePlatform


def test_get_chain_bilibili():
    chain = DownloaderFactory.get_chain(SourcePlatform.BILIBILI)
    assert len(chain) == 2
    assert type(chain[0]) is BBDownAdapter
    assert type(chain[1]) is YtDlpAdapter


def test_get_chain_douyin():
    chain = DownloaderFactory.get_chain(SourcePlatform.DOUYIN)
    assert len(chain) == 3
    assert type(chain[0]) is YtDlpAdapter
    assert type(chain[1]) is DouyinDownloaderAdapter
    assert type(chain[2]) is DouyinTikTokApiAdapter
