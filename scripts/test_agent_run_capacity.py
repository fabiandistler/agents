"""The shared Actions-listing reader, ``factory_github.actions_pages``: paging and its stops."""

from __future__ import annotations

import agent_run_capacity
import factory_github
import pytest
from factory_github_fake import FakeGitHub
from pr_github_client import PER_PAGE, FetchError

REPO = "fabiandistler/agents"
WORKFLOW = "implementer.yml"
RUNS = f"/repos/{REPO}/actions/workflows/{WORKFLOW}/runs"
START = "2026-11-10T10:00:00Z"


def runs(first_id: int, count: int) -> list[dict]:
    return [{"id": run_id, "event": "push"} for run_id in range(first_id, first_id + count)]


def listing(held: list[dict], **total_counts: object) -> FakeGitHub:
    """The implementer runs ``held``; ``total_counts`` as the fake's, by items key."""
    return FakeGitHub(repo=REPO, runs={WORKFLOW: held}, total_counts=total_counts)


def read(fake: FakeGitHub, items_key: str = "workflow_runs") -> list:
    pages = factory_github.actions_pages(fake, RUNS, items_key, {"event": "push"})
    return [item for page in pages for item in page]


def test_a_total_count_beyond_the_items_of_a_short_page_returns_those_items():
    # The four failed queue runs of issue #905 saw this shape.
    fake = listing([*runs(1, 1), {"id": 2, "event": "schedule"}], workflow_runs=200)
    assert read(fake) == runs(1, 1), "the caller's filter is kept"
    assert fake.requests == [f"GET {RUNS}"]


def test_a_listing_longer_than_one_page_is_read_to_its_end():
    fake = listing(runs(1, PER_PAGE + 5))
    assert read(fake) == runs(1, PER_PAGE + 5)
    assert fake.requests == [f"GET {RUNS}"] * 2, f"pages of {PER_PAGE}"


@pytest.mark.parametrize("second_page", [3, 0], ids=["short", "empty"])
def test_paging_stops_on_a_short_or_empty_page_before_total_count(second_page):
    fake = listing(runs(1, PER_PAGE + second_page), workflow_runs=10 * PER_PAGE)
    assert read(fake) == runs(1, PER_PAGE + second_page)
    assert fake.requests == [f"GET {RUNS}"] * 2


def test_paging_stops_once_total_count_items_are_held():
    fake = listing(runs(1, PER_PAGE + 1), workflow_runs=PER_PAGE)
    assert read(fake) == runs(1, PER_PAGE)
    assert fake.requests == [f"GET {RUNS}"]


@pytest.mark.parametrize(
    "total_count", [None, "200", 1.5, True], ids=["missing", "string", "float", "bool"]
)
def test_a_total_count_that_is_not_an_integer_is_an_api_error(total_count):
    with pytest.raises(FetchError, match="unexpected payload"):
        read(listing(runs(1, 1), workflow_runs=total_count))


def test_a_listing_without_the_items_key_is_an_api_error():
    with pytest.raises(FetchError, match="unexpected payload"):
        read(listing(runs(1, 1)), items_key="jobs")


def test_the_jobs_listing_of_a_working_run_tolerates_a_total_count_beyond_its_items():
    job = {"name": "implement", "status": "in_progress", "started_at": START}
    fake = FakeGitHub(
        repo=REPO,
        runs={WORKFLOW: [{"id": 5000, "status": "in_progress"}]},
        jobs={5000: [job]},
        total_counts={"jobs": 50},
    )
    working = agent_run_capacity.working_runs(fake, REPO, WORKFLOW, ("implement",))
    assert {run_id: start.isoformat() for run_id, start in working.items()} == {
        5000: "2026-11-10T10:00:00+00:00"
    }
