import subprocess
import sys
import textwrap

import pytest

from app.video.ffmpeg_runner import run_ffmpeg


def _patch_popen_to_fake_script(monkeypatch, script_path):
    real_popen = subprocess.Popen

    def fake_popen(cmd, **kwargs):
        return real_popen([sys.executable, str(script_path)], **kwargs)

    monkeypatch.setattr("app.video.ffmpeg_runner.subprocess.Popen", fake_popen)


def test_run_ffmpeg_reports_progress_percent(tmp_path, monkeypatch):
    script = tmp_path / "fake_ffmpeg.py"
    script.write_text(
        textwrap.dedent(
            """
            import sys
            print("frame=1")
            print("out_time_ms=1500000")
            print("out_time_ms=3000000")
            print("progress=end")
            sys.exit(0)
            """
        )
    )
    _patch_popen_to_fake_script(monkeypatch, script)

    seen: list[float] = []
    run_ffmpeg(["-i", "input.mp4"], total_duration_seconds=6.0, on_progress=seen.append)

    assert seen == [25.0, 50.0]


def test_run_ffmpeg_raises_runtime_error_on_nonzero_exit(tmp_path, monkeypatch):
    script = tmp_path / "fake_ffmpeg_fail.py"
    script.write_text(
        textwrap.dedent(
            """
            import sys
            print("some ffmpeg error output")
            sys.exit(1)
            """
        )
    )
    _patch_popen_to_fake_script(monkeypatch, script)

    with pytest.raises(RuntimeError, match="ffmpeg exited 1"):
        run_ffmpeg(["-i", "input.mp4"], total_duration_seconds=6.0)
