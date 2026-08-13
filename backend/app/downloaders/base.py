from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, ClassVar


@dataclass
class DownloadResult:
    file_path: Path
    title: str
    adapter_name: str
    # duration/width/height cố ý để None ở đây — service layer sẽ điền bằng ffprobe
    # (app.core.media_probe) sau khi download xong, không tin tưởng info do từng
    # adapter tự trả (không đồng nhất giữa các tool).


class DownloadError(Exception):
    def __init__(self, adapter_name: str, message: str):
        self.adapter_name = adapter_name
        self.message = message
        super().__init__(f"[{adapter_name}] {message}")


ProgressCallback = Callable[[float], None]


class VideoDownloader(ABC):
    name: ClassVar[str]

    @abstractmethod
    def download(
        self, url: str, dest_dir: Path, on_progress: ProgressCallback | None = None
    ) -> DownloadResult: ...
