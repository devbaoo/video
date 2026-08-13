import re
import sys
import textwrap

from app.downloaders.runner import run_with_progress

PROGRESS_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)%")


def test_run_with_progress_parses_percentages_in_order(tmp_path):
    script = tmp_path / "fake_tool.py"
    script.write_text(
        textwrap.dedent(
            """
            import sys
            print("starting download...")
            print("progress: 12.5%")
            print("progress: 58.0%")
            print("progress: 100.0%")
            sys.exit(0)
            """
        )
    )

    seen: list[float] = []
    returncode, output = run_with_progress(
        [sys.executable, str(script)], PROGRESS_RE, on_progress=seen.append
    )

    assert returncode == 0
    assert seen == [12.5, 58.0, 100.0]
    assert "100.0%" in output


def test_run_with_progress_nonzero_exit_code(tmp_path):
    script = tmp_path / "fake_fail.py"
    script.write_text(
        textwrap.dedent(
            """
            import sys
            print("some output before failing")
            print("error occurred", file=sys.stderr)
            sys.exit(1)
            """
        )
    )

    returncode, output = run_with_progress(
        [sys.executable, str(script)], PROGRESS_RE, on_progress=None
    )

    assert returncode == 1
    assert "some output before failing" in output
    assert "error occurred" in output
