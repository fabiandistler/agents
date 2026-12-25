"""Tests for the reading card in the sticky comment (scripts/pr_card_comment.py, ADR-0043)."""

from __future__ import annotations

import pr_plan
from pr_context_testkit import make_context
from pr_publish_testkit import REPO, comment_action, make_assessment, make_card, make_review

HEAD = "a" * 40
BLOB = f"https://github.com/{REPO}/blob/{HEAD}"
PLACES = [
    {"path": "docs/auf bau.md", "start": 3, "end": 3, "question": "Stimmt die Reihenfolge?"},
    {"path": "scripts/x#1.py", "start": 10, "end": 20, "question": "Soll das so?"},
]


def comment_body(**card: object) -> str:
    review = make_review(head_sha=HEAD, verdict="concerns", card=make_card(**card))
    context, assessment = make_context(head_sha=HEAD), make_assessment(head_sha=HEAD)
    return comment_action(pr_plan.plan_publish(context, assessment, review))["body"]


def test_the_card_opens_the_comment_and_the_bots_view_is_collapsed_below_it():
    body = comment_body(places=PLACES, live_only="Der erste echte Lauf.")

    card, bot_view = body.split("<details>")
    assert (
        card
        == f"""\
<!-- pr-review-bot -->
## Lesekarte: Lesen
**Du bist dran.** Das Review hat Bedenken, und auf diesem Branch bessert kein Agent von allein \
nach. Merge-Regel: ein Fehler hält den Merge auf.

Reviewed commit `aaaaaaa`.

**Vorher → Jetzt:** Vorher blieb der Fehler liegen → Jetzt geht er an den Agenten.

**Deine Stellen**

**Frage:** Stimmt die Reihenfolge?

{BLOB}/docs/auf%20bau.md?plain=1#L3

**Frage:** Soll das so?

{BLOB}/scripts/x%231.py#L10-L20

**Erst live prüfbar:** Der erste echte Lauf.

"""
    )
    assert "\nVerdict: **concerns**\n" in bot_view.split("</details>")[0]


def test_a_part_without_content_is_left_out():
    body = comment_body(places=[], live_only="")

    assert "**Deine Stellen**" not in body
    assert "**Erst live prüfbar:**" not in body


def test_while_an_agent_works_the_questions_wait_for_the_next_review():
    fault = {"path": "a.py", "line": 1, "severity": "warning", "message": "m", "suggestion": ""}
    card = make_card(places=PLACES, live_only="Der erste echte Lauf.")
    review = make_review(head_sha=HEAD, verdict="concerns", findings=[fault], card=card)
    context = make_context(head_sha=HEAD, head_ref="agent/x")

    plan = pr_plan.plan_publish(context, make_assessment(head_sha=HEAD), review)

    body = comment_action(plan)["body"]
    assert "**Noch nichts zu tun.** Der Agent bessert 1 Fehler nach" in body
    assert "**Vorher → Jetzt:**" in body
    assert "**Deine Stellen**" not in body
    assert "**Erst live prüfbar:**" not in body
