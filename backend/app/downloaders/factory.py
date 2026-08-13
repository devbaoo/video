from app.downloaders.base import VideoDownloader
from app.downloaders.bbdown_adapter import BBDownAdapter
from app.downloaders.douyin_downloader_adapter import DouyinDownloaderAdapter
from app.downloaders.douyin_tiktok_api_adapter import DouyinTikTokApiAdapter
from app.downloaders.ytdlp_adapter import YtDlpAdapter
from app.models.enums import SourcePlatform


class DownloaderFactory:
    _CHAINS: dict[SourcePlatform, list[type[VideoDownloader]]] = {
        SourcePlatform.BILIBILI: [BBDownAdapter, YtDlpAdapter],
        SourcePlatform.DOUYIN: [YtDlpAdapter, DouyinDownloaderAdapter, DouyinTikTokApiAdapter],
    }

    @classmethod
    def get_chain(cls, platform: SourcePlatform) -> list[VideoDownloader]:
        return [adapter_cls() for adapter_cls in cls._CHAINS[platform]]
