import json
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Video Localization App"
    environment: str = "development"

    database_url: str = "sqlite:///./data/app.db"
    redis_url: str = "redis://localhost:6379/0"

    openrouter_api_key: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    storage_dir: str = "./data/storage"
    cookies_dir: str = "./data/cookies"
    bbdown_path: str | None = None
    douyin_downloader_script_path: str | None = None
    douyin_tiktok_api_base_url: str = "http://localhost:8001"
    min_download_resolution_height: int = 720
    cors_allowed_origins: list[str] = ["http://localhost:5173"]

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: object) -> object:
        if isinstance(v, str):
            stripped = v.strip()
            try:
                return json.loads(stripped)
            except json.JSONDecodeError:
                return [o.strip() for o in stripped.split(",") if o.strip()]
        return v

    whisper_model_size: str = "large-v3-turbo"
    whisper_device: str = "auto"
    whisper_compute_type: str = "auto"
    stt_engine: str = "buzz"  # "faster_whisper" | "buzz" | "whisper_cpp"
    buzz_binary_path: str | None = None  # Path to Buzz.exe, leave None if in PATH
    whisper_cpp_binary_path: str | None = None
    whisper_cpp_model_path: str | None = None
    wer_threshold: float = 0.15

    translation_batch_size: int = 10
    translation_context_size: int = 2
    translation_max_retries: int = 1
    translation_fallback_model: str = "deepseek/deepseek-v4-pro"
    translation_parallel_workers: int = 4  # concurrent LLM API calls

    tts_parallel_workers: int = 3  # concurrent TTS HTTP calls per synthesis job

    subtitle_fonts_dir: str = "./assets/fonts"
    subtitle_default_font: str = "Noto Sans"

    tts_default_voice: str = "sweet-female-vietnamese"
    tts_available_voices: list[str] = ["sweet-female-vietnamese", "confident-male-vietnamese"]
    narration_background_volume: float = 0.15  # âm lượng nhạc nền gốc khi chọn mode "keep_low"


@lru_cache
def get_settings() -> Settings:
    return Settings()
