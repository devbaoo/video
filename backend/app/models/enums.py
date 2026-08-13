import enum


class SourcePlatform(str, enum.Enum):
    DOUYIN = "douyin"
    BILIBILI = "bilibili"


class EpisodeStatus(str, enum.Enum):
    PENDING = "pending"
    DOWNLOADING = "downloading"
    READY = "ready"
    FAILED = "failed"


class JobType(str, enum.Enum):
    DOWNLOAD = "download"
    TRANSCRIBE = "transcribe"
    TRANSLATE = "translate"
    BLUR_RENDER = "blur_render"
    SUBTITLE_BURN = "subtitle_burn"
    TTS = "tts"
    EXPORT = "export"


class JobStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    RETRYING = "retrying"


class SubtitleLanguage(str, enum.Enum):
    ZH = "zh"
    VI = "vi"


class SubtitleSource(str, enum.Enum):
    ASR = "asr"
    IMPORT = "import"
    TRANSLATED = "translated"


class AssetType(str, enum.Enum):
    RAW_VIDEO = "raw_video"
    BLURRED_VIDEO = "blurred_video"
    BURNED_VIDEO = "burned_video"
    NARRATION_AUDIO = "narration_audio"
    FINAL_VIDEO = "final_video"
    THUMBNAIL_PROMPT = "thumbnail_prompt"
