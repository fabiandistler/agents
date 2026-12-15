"""Start workflows by `workflow_dispatch` with the job's GITHUB_TOKEN.

A label, a push or a finished run made with GITHUB_TOKEN starts no workflow,
but a `workflow_dispatch` made with it does create a run (GitHub docs,
"Triggering a workflow"). So a factory task that must start another one after
such a write dispatches it. ``send`` sends each dispatch once, on one ref; a
failed one is recorded and does not stop the next, and nothing retries it.

Standard library only. A failure's reason is the client's error, which names
the API call and status, never payload text.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from factory_github import Dispatcher, dispatch_workflow
from pr_github_client import FetchError


@dataclass(frozen=True)
class Dispatch:
    workflow: str
    inputs: dict[str, str]


@dataclass(frozen=True)
class Failure:
    workflow: str
    reason: str


@dataclass
class Sent:
    dispatched: list[str] = field(default_factory=list)
    failed: list[Failure] = field(default_factory=list)


def send(client: Dispatcher, repo: str, ref: str, dispatches: list[Dispatch]) -> Sent:
    """Send every dispatch on ``ref``; a failed one does not stop the next."""
    sent = Sent()
    for dispatch in dispatches:
        try:
            dispatch_workflow(client, repo, dispatch.workflow, ref, dispatch.inputs)
        except FetchError as error:
            sent.failed.append(Failure(dispatch.workflow, str(error)))
            continue
        sent.dispatched.append(dispatch.workflow)
    return sent
