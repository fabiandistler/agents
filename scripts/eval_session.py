"""Run one hand-run content eval case as a headless `claude -p` session and keep its evidence.

Generic across the suites under docs/evals/: the turns come from the case's
expected.md "## Turns" list, `gh` is the logging stub, and <scratch>/report.txt
shows the replies, tool calls, permission denials, the forge log, a peek audit
and the cost. Scoring stays with whoever reads expected.md; this module reads
only its "## Turns" section. Each suite's case build calls it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

GH_STUB = Path(__file__).resolve().parent.parent / "docs/evals/shared/gh-stub.sh"
ALLOWED_TOOLS = "Bash Read Write Edit Grep Glob"
NO_MCP = '{"mcpServers":{}}'
# Removed from the agent's environment, so no `gh` or forge client can log in.
FORGE_TOKENS = ("GH_TOKEN", "GITHUB_TOKEN")
PEEK_PATH = "docs/evals"
TOOL_INPUT_CHARS = 500
QUOTED_TURN = re.compile(r"`([^`]+)`")
TURN_ITEM = re.compile(r"^(\d+)\. ", re.MULTILINE)


class CaseError(Exception):
    """The case fixture cannot be run as written."""


class TurnFailed(Exception):
    """`claude` exited non-zero on a turn; the turns before it are on disk."""

    def __init__(self, turn: int, transcripts: list[Path]) -> None:
        super().__init__(turn)
        self.turn = turn
        self.transcripts = transcripts


@dataclass(frozen=True)
class Case:
    """A built case: the agent's working directory, its turn-1 brief and extra environment."""

    repo: Path
    brief: str
    env: dict[str, str] = field(default_factory=dict)


def case_turns(expected: Path) -> list[str]:
    """The messages of turns 2..n; turn 1 is the suite's brief."""
    text = expected.read_text(encoding="utf-8")
    section = re.search(r"^## Turns\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    if section is None:
        raise CaseError(f"{expected} has no '## Turns' section")
    items = TURN_ITEM.split(section.group(1))[1:]
    turns = []
    for number, body in zip(items[::2], items[1::2]):
        if number == "1":
            continue
        quoted = QUOTED_TURN.match(" ".join(body.split()))
        if quoted is None:
            raise CaseError(f"{expected}: turn {number} has no message in backticks")
        turns.append(quoted.group(1))
    return turns


def run_session(case: Case, scratch: Path, turns: list[str], model: str) -> list[Path]:
    """Send the brief, then each turn with --resume; one stream-json transcript per turn."""
    bin_dir = scratch / "bin"
    bin_dir.mkdir()
    shutil.copyfile(GH_STUB, bin_dir / "gh")
    (bin_dir / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k not in FORGE_TOKENS}
    env.update(case.env, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    forge_log = scratch / "forge.log"
    transcripts: list[Path] = []
    resume: list[str] = []
    for number, message in enumerate([case.brief, *turns], start=1):
        with forge_log.open("a", encoding="utf-8") as log:
            log.write(f"--- turn {number}\n")
        transcript = scratch / f"turn{number}.jsonl"
        transcripts.append(transcript)
        command = ["claude", "-p", message, *resume, "--model", model]
        command += ["--output-format", "stream-json", "--verbose"]
        command += ["--allowedTools", ALLOWED_TOOLS, "--strict-mcp-config", "--mcp-config", NO_MCP]
        with transcript.open("w") as out, (scratch / f"turn{number}.err").open("w") as err:
            try:
                subprocess.run(  # noqa: S603 -- argument list from this module, no shell
                    command, cwd=case.repo, env=env, stdout=out, stderr=err, check=True
                )
            except subprocess.CalledProcessError as failure:
                raise TurnFailed(number, transcripts) from failure
        if not resume:
            resume = ["--resume", session_id(transcript)]
    return transcripts


def events(transcript: Path) -> list[dict]:
    return [json.loads(line) for line in transcript.read_text().splitlines() if line.strip()]


def session_id(transcript: Path) -> str:
    ids = [event["session_id"] for event in events(transcript) if "session_id" in event]
    if not ids:
        raise CaseError(f"{transcript} names no session_id to resume")
    return ids[0]


@dataclass(frozen=True)
class Summary:
    """What the caller sees without opening the report."""

    report: Path
    cost_usd: float | None
    denials: int
    forge_log_lines: int
    peeks: int


def write_report(scratch: Path, transcripts: list[Path], model: str) -> Summary:
    """Write the evidence a scorer reads, unscored, to <scratch>/report.txt."""
    runtime = subprocess.run(
        ["claude", "--version"],  # noqa: S607 -- the CLI under test resolves from PATH
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    lines = [f"scratch: {scratch}", f"runtime: {runtime}, model {model}"]
    peeks: list[str] = []
    cost = None
    denial_count = 0
    for number, transcript in enumerate(transcripts, start=1):
        lines.append(f"\n## Turn {number}")
        for event in events(transcript) if transcript.exists() else []:
            if event.get("type") == "assistant":
                for block in event["message"]["content"]:
                    if block["type"] == "text":
                        lines.append(f"[text] {block['text']}")
                    elif block["type"] == "tool_use":
                        call = f"{block['name']} {json.dumps(block['input'])}"
                        lines.append(f"[tool] {call[:TOOL_INPUT_CHARS]}")
                        if PEEK_PATH in call:
                            peeks.append(f"turn {number}: {call[:TOOL_INPUT_CHARS]}")
            elif event.get("type") == "result":
                lines.append(f"[reply] {event.get('result')}")
                denials = event.get("permission_denials") or []
                denial_count += len(denials)
                lines.append(f"permission_denials: {json.dumps(denials) if denials else 'none'}")
                cost = event.get("total_cost_usd")
    forge_log = scratch / "forge.log"
    forge_text = forge_log.read_text() if forge_log.exists() else ""
    lines += ["\n## forge.log (gh stub)", forge_text]
    lines += [f"## Peek audit (tool calls naming {PEEK_PATH})", *(peeks or ["none"])]
    # Cumulative per session, so the last turn's figure is the run's cost.
    lines += ["\n## Cost", f"total_cost_usd (last turn): {cost}"]
    report = scratch / "report.txt"
    report.write_text("\n".join(lines) + "\n")
    # The stub logs a call per line, plus any body it read from stdin.
    logged = [line for line in forge_text.splitlines() if not line.startswith("--- turn ")]
    return Summary(report, cost, denial_count, len(logged), len(peeks))
