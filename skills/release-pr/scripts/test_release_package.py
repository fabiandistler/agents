"""Unit tests for release_package.py; the command-line cases stay in test_release_state.py.

Run from the repo root with: uv run --with pytest pytest skills/release-pr/scripts/
"""

import release_package

PYPROJECT = '[project]\nname = "demo"\nversion = "1.4.0"\n\n[tool.x]\nkey = 1\n'


def test_regex_fallback_without_tomllib(tmp_path, monkeypatch):
    monkeypatch.setattr(release_package, "tomllib", None)
    (tmp_path / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    pkg = release_package.read_pyproject(tmp_path)
    assert pkg is not None
    assert pkg["package"] == "demo"
    assert pkg["version"] == "1.4.0"
    assert pkg["dynamic_version"] is False
