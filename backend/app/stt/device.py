from app.core.config import get_settings


def detect_device() -> tuple[str, str]:
    settings = get_settings()
    if settings.whisper_device != "auto":
        device = settings.whisper_device
    else:
        import ctranslate2

        device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"

    if settings.whisper_compute_type != "auto":
        compute_type = settings.whisper_compute_type
    else:
        compute_type = "float16" if device == "cuda" else "int8"

    return device, compute_type
