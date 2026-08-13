from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import ClassVar


@dataclass
class TranscriptionSegment:
    index: int
    start_seconds: float
    end_seconds: float
    text: str


@dataclass
class TranscriptionResult:
    segments: list[TranscriptionSegment]
    language: str

    def to_srt_string(self) -> str:
        import srt

        subs = [
            srt.Subtitle(
                index=s.index,
                start=timedelta(seconds=s.start_seconds),
                end=timedelta(seconds=s.end_seconds),
                content=s.text,
            )
            for s in self.segments
        ]
        return srt.compose(subs)


def parse_srt_segments(content: str) -> list[TranscriptionSegment]:
    import srt

    return [
        TranscriptionSegment(
            index=sub.index,
            start_seconds=sub.start.total_seconds(),
            end_seconds=sub.end.total_seconds(),
            text=sub.content,
        )
        for sub in srt.parse(content)
    ]


class TranscriptionError(Exception):
    def __init__(self, engine: str, message: str):
        self.engine = engine
        self.message = message
        super().__init__(f"[{engine}] {message}")


class Transcriber(ABC):
    name: ClassVar[str]

    @abstractmethod
    def transcribe(self, audio_path: Path, language: str = "zh") -> TranscriptionResult: ...
