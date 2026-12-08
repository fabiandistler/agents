"""Shape the comments and threads already on a pull request into discussion.md entries.

gather_inputs.py reads them from the forge; this module turns the GitHub REST
lists or the Azure DevOps threads into entries the classifier can name by id.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from comments import COMMENT_FOOTER
from forge_input import json_field


def github_discussion(
    review_comments: list[dict], reviews: list[dict], issue_comments: list[dict]
) -> list[Entry]:
    """Group review comments into threads by their first comment; REST has no resolved flag."""
    threads: dict[int, Entry] = {}
    for comment in review_comments:
        post = Post(github_login(comment), comment["body"])
        root = comment.get("in_reply_to_id")
        if root in threads:
            threads[root].posts.append(post)
            continue
        line = comment.get("line")
        where = f"{comment['path']}:{line}" if line else comment["path"]
        # A null line means the comment sits on a diff the head no longer has,
        # unless it is a comment on the whole file.
        outdated = line is None and comment.get("subject_type") != "file"
        state = "outdated" if outdated else "unknown"
        threads[comment["id"]] = Entry(f"thread {comment['id']}", where, state, [post])
    entries = list(threads.values())
    entries += [
        Entry(
            f"review {review['id']}", "PR level", None, [Post(github_login(review), review["body"])]
        )
        for review in reviews
        if (review.get("body") or "").strip()
    ]
    entries += [
        Entry(f"comment {c['id']}", "PR level", None, [Post(github_login(c), c["body"])])
        for c in issue_comments
    ]
    return entries


def azure_discussion(threads: list[dict]) -> list[Entry]:
    entries = []
    for thread in threads:
        posts = [
            Post((c.get("author") or {}).get("displayName") or "unknown", c.get("content") or "")
            for c in thread.get("comments", [])
            if c.get("commentType") != "system" and not c.get("isDeleted")
        ]
        if thread.get("isDeleted") or not posts or is_footer_thread(thread, posts):
            continue
        context = thread.get("threadContext") or {}
        where = "PR level"
        if context.get("filePath"):
            where = context["filePath"].lstrip("/")
            line = (context.get("rightFileStart") or {}).get("line")
            where += f":{line}" if line else ""
        state = AZURE_THREAD_STATE.get(thread.get("status"), "unknown")
        entries.append(Entry(f"thread {thread['id']}", where, state, posts))
    return entries


def github_json_discussion(discussion: dict) -> list[Entry]:
    """Check the --from-json `discussion` object (GitHub REST shapes) and shape it like the API."""
    review_comments: list = json_field(discussion, "review_comments", list)
    reviews: list = json_field(discussion, "reviews", list)
    issue_comments: list = json_field(discussion, "issue_comments", list)
    for records, body in (
        (review_comments, str),
        (reviews, (str, type(None))),
        (issue_comments, str),
    ):
        for record in records:
            # A review without a body is a bare approval; discussion.md skips it.
            json_field(record, "id", int)
            json_field(json_field(record, "user", dict), "login", str)
            json_field(record, "body", body)
    for comment in review_comments:
        json_field(comment, "path", str)
        for optional in ("line", "in_reply_to_id"):
            if comment.get(optional) is not None:
                json_field(comment, optional, int)
    return github_discussion(review_comments, reviews, issue_comments)


class Post(NamedTuple):
    author: str
    text: str


@dataclass
class Entry:
    """One comment, review or thread already on the PR, as discussion.md shows it."""

    ref: str
    where: str
    state: str | None
    posts: list[Post]

    def render(self) -> str:
        first, *replies = self.posts
        heading = " · ".join(filter(None, [self.ref, first.author, self.where, self.state]))
        parts = [f"## {heading}\n\n{quote(first.text)}\n"]
        parts += [f"Reply by {reply.author}:\n\n{quote(reply.text)}\n" for reply in replies]
        return "\n".join(parts)


def quote(text: str) -> str:
    """Quote every line of a post, so a commenter cannot write a heading or a reply line."""
    return "\n".join(f"> {line}".rstrip() for line in text.strip("\n").splitlines() or [""])


# Azure thread statuses; any other value, such as `unknown`, stays unknown.
AZURE_THREAD_STATE = {
    "active": "open",
    "pending": "open",
    "fixed": "resolved",
    "wontFix": "resolved",
    "closed": "resolved",
    "byDesign": "resolved",
}


def github_login(record: dict) -> str:
    return (record.get("user") or {}).get("login") or "unknown"


def is_footer_thread(thread: dict, posts: list[Post]) -> bool:
    """publish.md posts the protocol footer, plus any attribution, as a thread created closed."""
    return thread.get("status") == "closed" and len(posts) == 1 and COMMENT_FOOTER in posts[0].text
