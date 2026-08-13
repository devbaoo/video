import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect

BACKEND_DIR = Path(__file__).resolve().parents[2]

EXPECTED_TABLES = {
    "projects",
    "episodes",
    "jobs",
    "subtitle_tracks",
    "asset_files",
    "thumbnail_templates",
    "blur_regions",
}


def test_alembic_upgrade_head_creates_all_tables(tmp_path):
    db_file = tmp_path / "test_migrations.db"
    db_url = f"sqlite:///{db_file}"

    env = os.environ.copy()
    env["DATABASE_URL"] = db_url

    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr

    engine = create_engine(db_url)
    table_names = set(inspect(engine).get_table_names())

    assert EXPECTED_TABLES.issubset(table_names)
