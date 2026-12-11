"""The check tools pin a uv that can build the ty hook (#1354).

prek builds Python hooks with the uv next to its own binary before any uv on
PATH, so pinning uv in scripts/check_all.requirements.txt puts it beside prek
in CI and in the cloud session's venv (.claude/hooks/session-start.sh). The
cloud image's uv 0.11.32 fails on ty-pre-commit v0.0.112's hashed build
constraints; 0.13.9 builds them (measured 2026-12-11 with prek 0.6.0).
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECK_REQUIREMENTS = REPO_ROOT / "scripts" / "check_all.requirements.txt"
OLDEST_UV_THAT_BUILDS_TY = (0, 13, 9)


def pinned_version(package: str) -> tuple[int, ...]:
    requirements = CHECK_REQUIREMENTS.read_text(encoding="utf-8")
    pins = re.findall(rf"^{re.escape(package)}==([0-9.]+)$", requirements, re.MULTILINE)
    assert len(pins) == 1, f"expected one {package}== pin, found {len(pins)}"
    return tuple(int(part) for part in pins[0].split("."))


def test_uv_is_pinned_beside_prek():
    assert pinned_version("prek")
    assert pinned_version("uv")


def test_the_uv_pin_builds_the_ty_hook():
    assert pinned_version("uv") >= OLDEST_UV_THAT_BUILDS_TY


def test_the_session_start_hook_installs_the_pins_into_the_venv_prek_runs_from():
    hook = (REPO_ROOT / ".claude" / "hooks" / "session-start.sh").read_text(encoding="utf-8")
    assert "reqs=scripts/check_all.requirements.txt" in hook
    assert '"$venv/bin/python3" -m pip install' in hook
