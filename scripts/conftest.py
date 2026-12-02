"""Fixtures of the habit_on_stop.py tests: a throwaway project, session state and a stub mapper."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from new_smells_testkit import init_project


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_project(tmp_path / "project")


@pytest.fixture
def state_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Session state lands in a throwaway $XDG_STATE_HOME, never in the real one."""
    home = tmp_path / "xdg-state"
    monkeypatch.setenv("XDG_STATE_HOME", str(home))
    return home


@pytest.fixture
def mapper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A stub habit-mapper first on PATH; returns the file its stdin lands in."""
    stub_bin = tmp_path / "stub-bin"
    stub_bin.mkdir()
    received = tmp_path / "mapper-stdin.json"
    stub = stub_bin / "habit-mapper"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        f"cat > '{received}'\n"
        'echo "GUIDE for $(pwd)"\n'
        'echo "mapper broke" >&2\n'
        'exit "${STUB_MAPPER_EXIT:-1}"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stub_bin}{os.pathsep}{os.environ['PATH']}")
    return received
