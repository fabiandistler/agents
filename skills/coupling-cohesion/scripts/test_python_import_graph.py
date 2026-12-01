import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("python_import_graph.py")
METRICS = Path(__file__).with_name("coupling_metrics.py")


def run(script, *args):
    return subprocess.run(  # noqa: S603 -- test invokes its own scripts with argv, no shell.
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def write(root, rel, body):
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(body)


def graph(root):
    proc = run(SCRIPT, str(root))
    assert proc.returncode == 0, proc.stderr
    model = json.loads(proc.stdout)
    return {c["name"]: c for c in model["components"]}, sorted(map(tuple, model["edges"]))


def test_flat_scripts_dir_edges_and_counts(tmp_path):
    write(
        tmp_path,
        "core.py",
        "from typing import Protocol\nclass Port(Protocol): ...\ndef f(): ...\n",
    )
    write(tmp_path, "app.py", "import core\nimport json\nfrom core import f\n")
    write(tmp_path, "test_app.py", "import app\n")
    write(tmp_path, "conftest.py", "import core\n")
    components, edges = graph(tmp_path)
    assert set(components) == {"core", "app"}
    assert edges == [("app", "core")]
    assert components["core"]["abstract"] == 1
    assert components["core"]["concrete"] == 1


def test_package_relative_and_submodule_imports(tmp_path):
    write(tmp_path, "pkg/__init__.py", "")
    write(tmp_path, "pkg/models.py", "from abc import ABC\nclass Base(ABC): ...\n")
    write(tmp_path, "pkg/service.py", "from . import models\nfrom .models import Base\n")
    write(tmp_path, "pkg/api.py", "from pkg import service\n")
    write(tmp_path, "pkg/tests/test_api.py", "from pkg import api\n")
    components, edges = graph(tmp_path)
    assert "pkg.tests.test_api" not in components
    assert edges == [("pkg.api", "pkg.service"), ("pkg.service", "pkg.models")]
    assert components["pkg.models"]["abstract"] == 1


def test_importlib_literal_counts_as_edge(tmp_path):
    write(tmp_path, "plugin.py", "def run(): ...\n")
    write(tmp_path, "loader.py", "import importlib\nm = importlib.import_module('plugin')\n")
    _, edges = graph(tmp_path)
    assert edges == [("loader", "plugin")]


def test_output_feeds_coupling_metrics(tmp_path):
    write(tmp_path, "core.py", "def f(): ...\n")
    write(tmp_path, "app.py", "import core\n")
    out = tmp_path / "graph.json"
    assert run(SCRIPT, str(tmp_path), "--output", str(out)).returncode == 0
    metrics = run(METRICS, str(out), "--json")
    assert metrics.returncode == 0, metrics.stderr
    assert {r["name"] for r in json.loads(metrics.stdout)} == {"core", "app"}


def test_syntax_error_is_skipped_with_warning(tmp_path):
    write(tmp_path, "ok.py", "def f(): ...\n")
    write(tmp_path, "broken.py", "def (:\n")
    proc = run(SCRIPT, str(tmp_path))
    assert proc.returncode == 0
    assert "broken.py" in proc.stderr
    assert [c["name"] for c in json.loads(proc.stdout)["components"]] == ["ok"]


def test_missing_root_is_1(assert_exit_cause):
    assert_exit_cause(run(SCRIPT, "/nope"), 1)


def test_no_python_files_is_3(tmp_path, assert_exit_cause):
    write(tmp_path, "notes.txt", "hi\n")
    assert_exit_cause(run(SCRIPT, str(tmp_path)), 3)


def test_unwritable_output_is_3(tmp_path, assert_exit_cause):
    write(tmp_path, "core.py", "def f(): ...\n")
    target = tmp_path / "missing-dir" / "graph.json"
    assert_exit_cause(run(SCRIPT, str(tmp_path), "--output", str(target)), 3)


def test_help_is_short_and_narrow():
    proc = run(SCRIPT, "--help")
    assert proc.returncode == 0
    lines = proc.stdout.splitlines()
    assert len(lines) <= 25
    assert max(len(line) for line in lines) <= 100
