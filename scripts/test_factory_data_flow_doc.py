"""docs/factory/data-flow.md names every marker and artifact one factory run hands the next.

The markers are defined once, as the `MarkerKind` constants of
factory_handoff.py; the artifacts are the `name` inputs of the upload-artifact
steps in the factory's reusable workflows. The page is their reference, so a
new marker or artifact without a row there fails here.
"""

from __future__ import annotations

from pathlib import Path

import factory_handoff
import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA_FLOW = (ROOT / "docs" / "factory" / "data-flow.md").read_text(encoding="utf-8")
WORKFLOWS = ROOT / ".github" / "workflows"
UPLOAD_ARTIFACT = "actions/upload-artifact@"

MARKERS = sorted(
    (
        kind
        for kind in vars(factory_handoff).values()
        if isinstance(kind, factory_handoff.MarkerKind)
    ),
    key=lambda kind: kind.template,
)


def artifact_names() -> list[str]:
    names = set()
    for path in sorted(WORKFLOWS.glob("factory-*.yml")):
        jobs = yaml.safe_load(path.read_text(encoding="utf-8")).get("jobs") or {}
        for job in jobs.values():
            for step in job.get("steps") or []:
                if str(step.get("uses", "")).startswith(UPLOAD_ARTIFACT):
                    names.add(step["with"]["name"])
    return sorted(names)


def test_reads_the_markers_and_artifacts():
    assert factory_handoff.HAND_PART in MARKERS
    assert "pr-context" in artifact_names()


@pytest.mark.parametrize("kind", MARKERS, ids=lambda kind: kind.name)
def test_data_flow_names_every_marker(kind):
    # The template up to its first field, such as `<!-- rework-round:`.
    opening = kind.template.split("{", 1)[0]
    assert opening in DATA_FLOW, f"data-flow.md has no row for {kind.template}"


@pytest.mark.parametrize("name", artifact_names())
def test_data_flow_names_every_artifact(name):
    assert f"`{name}`" in DATA_FLOW, f"data-flow.md has no row for artifact {name}"
