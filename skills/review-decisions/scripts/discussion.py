"""Shape the comments and threads already on a pull request into discussion.md entries.

gather_inputs.py reads them from the forge; this module turns the GitHub REST
lists or the Azure DevOps threads into entries the classifier can name by id.
"""

from __future__ import annotations

from comments import COMMENT_FOOTER


class DiscussionFormatError(Exception):
    """The --from-json discussion object does not have the GitHub REST shape; names the field."""


class Entry:
    """One comment, review or thread already on the PR, as discussion.md shows it."""

    def __init__(self, ref: str, where: str, state: str | None, posts: list[tuple[str, str]]):
        self.ref, self.where, self.state, self.posts = ref, where, state, posts

    def render(self) -> str:
        author = self.posts[0][0]
        heading = " · ".join(filter(None, [self.ref, author, self.where, self.state]))
        parts = [f"## {heading}\n\n{self.posts[0][1]}\n"]
        parts += [f"Reply by {name}:\n\n{text}\n" for name, text in self.posts[1:]]
        return "\n".join(parts)


def github_login(record: dict) -> str:
    return (record.get("user") or {}).get("login") or "unknown"


def github_discussion(
    review_comments: list[dict], reviews: list[dict], issue_comments: list[dict]
) -> list[Entry]:
    """Group review comments into threads by their first comment; REST has no resolved flag."""
    threads: dict[int, Entry] = {}
    for comment in review_comments:
        root = comment.get("in_reply_to_id")
        if root in threads:
            threads[root].posts.append((github_login(comment), comment["body"]))
            continue
        line = comment.get("line")
        # A null line means the comment sits on a diff the head no longer has.
        where = f"{comment['path']}:{line}" if line else comment["path"]
        state = "unknown" if line else "outdated"
        posts = [(github_login(comment), comment["body"])]
        threads[comment["id"]] = Entry(f"thread {comment['id']}", where, state, posts)
    entries = list(threads.values())
    entries += [
        Entry(f"review {review['id']}", "PR level", None, [(github_login(review), review["body"])])
        for review in reviews
        if (review.get("body") or "").strip()
    ]
    entries += [
        Entry(f"comment {c['id']}", "PR level", None, [(github_login(c), c["body"])])
        for c in issue_comments
    ]
    return entries


# Azure thread statuses; any other value, such as `unknown`, stays unknown.
AZURE_THREAD_STATE = {
    "active": "open",
    "pending": "open",
    "fixed": "resolved",
    "wontFix": "resolved",
    "closed": "resolved",
    "byDesign": "resolved",
}


def azure_discussion(threads: list[dict]) -> list[Entry]:
    entries = []
    for thread in threads:
        posts = [
            ((c.get("author") or {}).get("displayName") or "unknown", c.get("content") or "")
            for c in thread.get("comments", [])
            if c.get("commentType") != "system" and not c.get("isDeleted")
        ]
        if thread.get("isDeleted") or not posts:
            continue
        status = thread.get("status")
        # publish.md posts the protocol footer as a thread of its own, created closed.
        if status == "closed" and len(posts) == 1 and posts[0][1].strip().endswith(COMMENT_FOOTER):
            continue
        context = thread.get("threadContext") or {}
        where = "PR level"
        if context.get("filePath"):
            where = context["filePath"].lstrip("/")
            line = (context.get("rightFileStart") or {}).get("line")
            where += f":{line}" if line else ""
        state = AZURE_THREAD_STATE.get(status, "unknown")
        entries.append(Entry(f"thread {thread['id']}", where, state, posts))
    return entries


def github_json_discussion(discussion: dict) -> list[Entry]:
    """Check the --from-json `discussion` object (GitHub REST shapes) and shape it like the API."""
    review_comments: list = check(discussion, "review_comments", list)
    reviews: list = check(discussion, "reviews", list)
    issue_comments: list = check(discussion, "issue_comments", list)
    for records, body in (
        (review_comments, str),
        (reviews, (str, type(None))),
        (issue_comments, str),
    ):
        for record in records:
            # A review without a body is a bare approval; discussion.md skips it.
            check(record, "id", int)
            check(check(record, "user", dict), "login", str)
            check(record, "body", body)
    for comment in review_comments:
        check(comment, "path", str)
        for optional in ("line", "in_reply_to_id"):
            if comment.get(optional) is not None:
                check(comment, optional, int)
    return github_discussion(review_comments, reviews, issue_comments)


def check(record: object, name: str, expected: type | tuple[type, ...]):
    if not isinstance(record, dict) or not isinstance(record.get(name), expected):
        raise DiscussionFormatError(f"missing or invalid discussion field {name}")
    value = record[name]
    if isinstance(value, str):
        # discussion.md is written as UTF-8; a lone surrogate cannot be.
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as err:
            raise DiscussionFormatError(f"invalid Unicode in discussion field {name}") from err
    return value
