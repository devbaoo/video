"""
Regression test: ensure filenames are NEVER derived from user-controlled title fields.

Background: Video titles can contain special characters (/, \, :, *, ?, ", <, >, |, etc.)
that are invalid in filenames on various OS. Using title directly to build Path(...)
would cause crashes or security issues (path traversal).

Convention: Always use episode_id (int) or other safe identifiers for filenames/directories.
"""

import subprocess
import re


def test_no_title_in_path_construction():
    """
    Grep the entire app/ directory to ensure no code uses .title or ['title']
    to construct file paths directly.

    Allowed patterns (not flagged):
    - Logging/comments containing 'title'
    - Using title for display purposes (UI, reports)
    - Metadata JSON (title stored as data, not filename)

    Disallowed patterns (should NOT exist):
    - Path(...title...) or / ... / title
    - f".../{title}..." or f"...\\{title}..."
    - open(title, ...) or open(f"...{title}...", ...)
    """
    # Run grep to find suspicious patterns
    # We look for common patterns where title might be used in path construction
    result = subprocess.run(
        [
            "grep",
            "-rn",
            "--include=*.py",
            "-E",
            r'(Path\([^)]*\.title|Path\([^)]*\[[\"\']title[\"\']|/\{[^}]*\.title|/\{[^}]*\[[\"\']title[\"\']|open\([^,]*\.title|open\([^,]*\[[\"\']title[\"\'])',
            "app/"
        ],
        capture_output=True,
        text=True,
        cwd="."
    )

    # If grep finds anything, fail the test
    if result.returncode == 0 and result.stdout.strip():
        matches = result.stdout.strip().split("\n")
        # Filter out false positives (comments, docstrings)
        suspicious_lines = []
        for match in matches:
            # Skip lines that are clearly comments or docstrings
            line_content = match.split(":", 2)[-1] if ":" in match else match
            stripped = line_content.strip()
            if stripped.startswith("#") or '"""' in stripped or "'''" in stripped:
                continue
            # Skip if it's clearly metadata assignment (e.g., metadata_json = {"title": ...})
            if "metadata" in stripped.lower() and ("{" in stripped or "[" in stripped):
                continue
            suspicious_lines.append(match)

        if suspicious_lines:
            fail_msg = (
                "Found suspicious usage of 'title' in path construction:\n\n"
                + "\n".join(suspicious_lines)
                + "\n\nFilenames MUST use episode_id or other safe identifiers, "
                "NEVER user-controlled title fields."
            )
            assert False, fail_msg

    # If grep found nothing (returncode != 0), that's good - test passes
    assert True, "No suspicious title-in-path usage found"


def test_episode_storage_uses_episode_id():
    """
    Spot-check: verify that our storage paths use episode_id, not title.
    This is a whitebox test of app/core/storage.py conventions.
    """
    from app.core.storage import get_episode_dir

    # Mock an episode ID
    test_episode_id = 42

    episode_dir = get_episode_dir(test_episode_id)

    # The path should contain the episode_id as a string
    assert "42" in str(episode_dir) or "episode_42" in str(episode_dir).lower()

    # The path should NOT contain any placeholders like {title}
    assert "{title}" not in str(episode_dir)
    assert "{name}" not in str(episode_dir)
