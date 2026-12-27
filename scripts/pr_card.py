#!/usr/bin/env python3
"""Have a second model write the reading card and join it to a finished review (ADR-0043).

The model sees what the review model saw, with the line numbers of the new file in the diff.
Its system prompt is ``pr_card_prompt.md`` around the prompt of the ``lesekarte`` skill: German,
because the card is and because that wording was measured. The faults on the card become findings
of the review, so the verdict, the inline comments and Rework need no rule of their own for them.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pr_cli
from factory_prompt import read_criteria
from issue_triage_answer import AnswerError, json_object_in
from pr_card_record import BACK, PARTIAL_REASON, READ, THROUGH, parse_card
from pr_context import SEVERITIES, Finding
from pr_diff import number_head_lines
from pr_review import build_request
from pr_review_claude import API_KEY_ENV, TOKEN_ENV, ProviderError, run_claude
from pr_review_response import InputCoverage, stricter_verdict

CARD_MODEL = "sonnet"
CARD_PROMPT_SOURCE = "skills/lesekarte/references/karte.md"
QUESTION_REASON = "Die Karte hat noch eine Frage an dich."
FAULT_MARK = "Lesekarte: "  # opens the message of every finding that is a fault on a card
EXIT_NO_CARD = 1  # not the failed write that code 1 means in pr_cli
EPILOG = """\
examples:
  python3 scripts/pr_card.py --context context.json --review review.json --workspace base
  python3 scripts/pr_card.py --context c.json --review r.json --workspace . > joined.json

exit: 0 success | 1 no card: the call failed or its answer is no card | 2 usage | 3 bad input"""


def _system_prompt() -> str:
    prompt = Path(__file__).with_name("pr_card_prompt.md").read_text(encoding="utf-8")
    harness, answer_rules = prompt.split("<!-- lesekarte:prompt -->")
    _, marked = read_criteria(CARD_PROMPT_SOURCE).split("<!-- BEGIN lesekarte:prompt -->")
    card_prompt, _ = marked.split("<!-- END lesekarte:prompt -->")
    return harness + card_prompt.strip() + answer_rules


def build_card_request(context: dict) -> tuple[dict, InputCoverage]:
    """The review's request for a numbered diff, with the card's own prompt and model."""
    numbered = {**context, "diff": number_head_lines(context["diff"])}
    request, coverage = build_request(numbered)
    system = {"role": "system", "content": _system_prompt()}
    return {"model": CARD_MODEL, "messages": [system, request["messages"][1]]}, coverage


def card_in(answer: str, context: dict, coverage: InputCoverage, workspace: Path) -> dict:
    """The card in a model's answer; ``AnswerError`` names every wrong field.

    A card that cannot vouch for a merge nobody reads comes back in lane ``Lesen``, with a fixed
    reason: its own may argue for the lane it had.
    """
    card, findings = parse_card(json_object_in(answer))
    changed = {entry["path"] for entry in context["files"]}
    findings = findings or [
        Finding(("card", name, index, "path"), "a changed file or a file of the base tree")
        for name in ("faults", "places")
        for index, entry in enumerate(card[name])
        if entry["path"] not in changed and not os.path.isfile(f"{workspace}/{entry['path']}")
    ]
    if findings:
        raise AnswerError("; ".join(str(finding) for finding in findings))
    if coverage.partial and card["lane"] != BACK:
        return {**card, "lane": READ, "lane_reason": PARTIAL_REASON}
    if card["lane"] == THROUGH and card["places"]:
        return {**card, "lane": READ, "lane_reason": QUESTION_REASON}
    return card


def join_card(review: dict, card: dict) -> dict:
    """``review`` with the card, its faults as findings and the verdict they demand.

    They join after ``parse_response``, whose re-review rule lowers a warning that is neither on
    a newly changed line nor like an earlier finding. A card words a fault anew each time, so
    under that rule a fault nobody fixed would pass.
    """
    faults = [
        {
            "path": fault["path"],
            "line": fault["line"],
            "severity": "info" if fault["text_only"] else "warning",
            "message": f"{FAULT_MARK}{fault['when']} → {fault['wrong']}",
            "suggestion": "",
        }
        for fault in card["faults"]
    ]
    findings = _listed_once(review["findings"], faults)
    verdict = stricter_verdict(review["verdict"], findings)
    return {**review, "verdict": verdict, "findings": findings, "card": card}


def _listed_once(findings: list[dict], faults: list[dict]) -> list[dict]:
    """``findings`` and ``faults``, but a fault that an earlier card named too only once.

    The review repeats such a fault word for word while it is open, and this card words it anew,
    so only the line tells that both mean the same one. The repeated ones stay, as the review has
    just found them open, unless the card's are graver or, as grave, more.
    """
    repeated = [finding for finding in findings if finding["message"].startswith(FAULT_MARK)]

    def card_wins(entry: dict) -> bool:
        return _severities_beside(entry, faults) > _severities_beside(entry, repeated)

    kept = [f for f in findings if f not in repeated or not card_wins(f)]
    return kept + [fault for fault in faults if card_wins(fault)]


def _severities_beside(entry: dict, entries: list[dict]) -> list[int]:
    """How severe the ``entries`` on the line of ``entry`` are, the gravest first."""
    line = entry["path"], entry["line"]
    beside = [SEVERITIES.index(e["severity"]) for e in entries if (e["path"], e["line"]) == line]
    return sorted(beside, reverse=True)


def _review_with_card(context: dict, review: dict, workspace: Path) -> dict:
    request, coverage = build_card_request(context)
    api_key = os.environ.get(API_KEY_ENV)
    answer = run_claude(request, os.environ.get(TOKEN_ENV), workspace, api_key=api_key)
    return join_card(review, card_in(answer, context, coverage, workspace))


def _parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--context", required=True, help="context JSON produced by pr_github.py")
    parser.add_argument("--review", required=True, help="what pr_review.py printed for it")
    parser.add_argument("--workspace", required=True, type=Path, help="base checkout to read in")
    arguments = parser.parse_args(argv)
    if not arguments.workspace.is_dir():
        parser.error("--workspace is not a directory")
    return arguments


def main(argv: list[str] | None = None) -> int:
    arguments = _parse_arguments(argv)
    try:
        context = pr_cli.read_json_object(arguments.context, "--context")
        review = pr_cli.read_json_object(arguments.review, "--review")
    except pr_cli.InputError as error:
        print(f"pr_card.py: {error}", file=sys.stderr)
        return pr_cli.EXIT_BAD_INPUT
    if review.get("status") == "ok":
        try:
            review = _review_with_card(context, review, arguments.workspace)
        except (ProviderError, AnswerError) as error:
            print(f"pr_card.py: no card: {error}", file=sys.stderr)
            return EXIT_NO_CARD
    pr_cli.print_json(review)
    return pr_cli.EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
