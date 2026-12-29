"""The updater as a process of its own: what its imports register (D553).

In the test process `user` is registered by everything else, which is how
the updater shipped unable to flush a Job: its first claim sorted tables
by FK and found no `user`. This asks a fresh interpreter, importing only
what the updater process imports.
"""

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]

SCRIPT = """
import app.updater
from sqlmodel import SQLModel

assert "user" in SQLModel.metadata.tables, sorted(SQLModel.metadata.tables)
from app.jobs.models import Job

foreign_key = next(iter(Job.__table__.c.owner_id.foreign_keys))
assert foreign_key.column.table.name == "user"
"""


def test_the_updater_process_registers_the_job_fk_target() -> None:
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr
