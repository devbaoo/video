import ctranslate2

from app.core.config import get_settings
from app.stt.device import detect_device


def test_detect_device_cuda_available(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)

    device, compute_type = detect_device()

    assert device == "cuda"
    assert compute_type == "float16"


def test_detect_device_cuda_unavailable(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 0)

    device, compute_type = detect_device()

    assert device == "cpu"
    assert compute_type == "int8"


def test_detect_device_forced_cpu_ignores_cuda_detection(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("WHISPER_DEVICE", "cpu")
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)

    device, compute_type = detect_device()

    assert device == "cpu"
    get_settings.cache_clear()
