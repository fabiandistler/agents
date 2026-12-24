"""Pull request payloads and state helpers of ``factory_github_fake``, as GitHub derives them.

Split from ``factory_github_fake.py`` to keep that file under the 5000-token
file budget that ``.pre-commit-config.yaml`` enforces; only the fake imports
this module.
"""

from __future__ import annotations


def diff(files: list[dict]) -> str:
    """The diff GitHub serves for a pull request that changes ``files``."""
    return "".join(f"diff --git a/{f['filename']} b/{f['filename']}\n{f['patch']}\n" for f in files)


def payload(pull: dict, read: dict, issue: dict | None) -> dict:
    """``pull`` with ``read`` laid over it; GitHub holds its labels on its ``issue``."""
    served = {**pull, **read}
    if issue is not None:
        served["labels"] = [{"name": name} for name in issue["labels"]]
    return served


def auto_merge(mutation: str, variables: object, login: str) -> dict | None:
    """A pull request's ``auto_merge`` after GitHub accepted ``mutation`` from ``login``."""
    if mutation == "disablePullRequestAutoMerge":
        return None
    if not isinstance(variables, dict):
        raise TypeError("an accepted enable mutation carries its variables as an object")
    method = variables.get("mergeMethod")
    if not isinstance(method, str):
        # GitHub would apply the repository default; the fake must not invent one.
        raise TypeError("an accepted enable mutation names its mergeMethod as a string")
    return {"merge_method": method.lower(), "enabled_by": {"login": login}}


def assign(held: list[dict], logins: object) -> None:
    # GitHub holds a login once, however often it is requested.
    for login in logins if isinstance(logins, list) else []:
        if {"login": login} not in held:
            held.append({"login": login})


def in_state(items, params: dict[str, object]) -> list[dict]:
    # GitHub lists open issues and pull requests unless asked for another state.
    state = params.get("state", "open")
    return [item for item in items if state in ("all", item.get("state"))]


def sorted_pulls(pulls, params: dict[str, object]) -> list[dict]:
    listed = in_state(pulls, params)
    if params.get("sort") == "updated":
        # GitHub lists pull requests in this order oldest first unless asked for `desc`.
        newest_first = params.get("direction") == "desc"
        listed.sort(key=lambda pull: pull["updated_at"], reverse=newest_first)
    return listed


def combined_status(sha: str, statuses: list[dict]) -> dict:
    # The combined status holds the latest status of each context.
    latest = {status["context"]: status for status in statuses}
    return {"sha": sha, "statuses": list(latest.values())}


# The state GitHub gives a submitted review, by the event that submitted it.
_REVIEW_STATES = {
    "COMMENT": "COMMENTED",
    "APPROVE": "APPROVED",
    "REQUEST_CHANGES": "CHANGES_REQUESTED",
}


def submitted_review(payload: dict[str, object], login: str, review_id: int) -> dict | None:
    """The review ``login`` submits with ``payload``; None where GitHub answers 422."""
    event = payload.get("event")
    if event not in _REVIEW_STATES or not isinstance(payload.get("commit_id"), str):
        return None
    return {
        "id": review_id,
        "user": {"login": login},
        "state": _REVIEW_STATES[str(event)],
        "commit_id": payload["commit_id"],
        "body": payload.get("body"),
    }
