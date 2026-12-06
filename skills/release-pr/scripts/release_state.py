#!/usr/bin/env python3
"""Report the release state of an R, Python or generic project as JSON.

Answers the questions a release needs answered before anything is edited:
which version the package declares, which version the top changelog heading
names and whether it has entries, which tag was released last, what the
commits since that tag suggest as the next bump, and where else the current
version string appears in tracked files, and which forge hosts the remote
(github, gitlab, azure, or unknown) so the caller picks the right CLI.

The package is detected from `DESCRIPTION` (R, changelog `NEWS.md`) or
`pyproject.toml` with a `[project]` table (Python, changelog `CHANGELOG.md`);
failing both, from a root `VERSION` file holding exactly `X.Y.Z` (generic,
changelog `CHANGELOG.md`, named after the remote's repository).
R versions are compared on their leading numeric components; a fourth component
of 9000 or more (R) or a `(development version)` / `[Unreleased]` heading marks
a development state. Python versions follow PEP 440 (release, pre, dev, post);
`released` means an exact tag `<prefix><version>` exists.

STATE is one of:

  consistent    version == top heading, the heading has entries, and no tag
                carries this version yet: ready to tag.
  released      the declared version already has a tag: the next change must
                bump before it can be released.
  open-heading  version == top heading but the heading is empty: a bump that
                ran ahead of its entries. Fill it, or re-set the version.
  development   a dev suffix or an Unreleased/development heading: the
                release step replaces it with the concrete version.
  mismatch      version and top heading disagree, or no changelog exists.
  unversioned   none of the three markers: the release creates VERSION and
                CHANGELOG.md; the first version is 0.1.0 or bumps the last tag.

Exit codes: 0 state is consistent, released, development, open-heading or
unversioned (an open heading is adopted and a missing VERSION is created, not
fixed, so neither must stop a caller); 1 usage error; 2 the requested language
is missing, R and Python are ambiguous without --language, or pyproject.toml or
VERSION is malformed; 3 state is mismatch, details in the JSON; 4 git
unavailable or no commits.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from release_changelog import read_changelog, section
from release_package import detect

DEV_R = 9000
MAX_MENTIONS = 20
CONVENTIONAL = re.compile(r"^(?P<type>[a-z]+)(?:\([^)]*\))?(?P<bang>!)?:\s")
PEP440 = re.compile(
    r"^v?(?P<release>\d+(?:\.\d+)*)(?P<pre>(?:a|b|rc)\d+)?(?P<post>\.post\d+)?(?P<dev>\.dev\d+)?(?:\+.+)?$",
    re.IGNORECASE,
)
# A remote URL's scheme and authority (userinfo, host, port), or scp-style
# `[user@]host:`, which Git recognizes only with no slash before the first colon.
REMOTE_HOST = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/]*|^[^/:]*:")


def pep440_release(version: str | None) -> str | None:
    if not version:
        return None
    m = PEP440.match(version.strip())
    if not m:
        return None
    return m.group("release")


def normalize_python(version: str | None) -> str:
    if not version:
        return ""
    v = version.strip()
    if len(v) > 1 and v[0] in "vV" and v[1].isdigit():
        v = v[1:]
    return v.lower()


def tag_exact(repo: Path, candidate: str) -> bool:
    if not candidate:
        return False
    out = subprocess.run(  # noqa: S603 -- read-only Git argv; no shell.
        [  # noqa: S607 -- Git intentionally resolves from PATH.
            "git",
            "-C",
            str(repo),
            "rev-parse",
            "-q",
            "--verify",
            f"refs/tags/{candidate}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return out.returncode == 0


def usage_error(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def git(repo: Path, *args: str, ok_codes: frozenset[int] = frozenset({0})) -> str:
    """Run a read-only git command; exit 4 if git is missing or exits outside ok_codes."""
    try:
        out = subprocess.run(  # noqa: S603 -- internal read-only Git argv; no shell.
            ["git", "-C", str(repo), *args],  # noqa: S607 -- Git intentionally resolves from PATH.
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        print("error: git not found", file=sys.stderr)
        sys.exit(4)
    if out.returncode not in ok_codes:
        print(f"error: git {' '.join(args)}: {out.stderr.strip()}", file=sys.stderr)
        sys.exit(4)
    return out.stdout


# --- versions ----------------------------------------------------------------


def numeric(version: str | None) -> tuple[int, ...]:
    if not version:
        return ()
    m = re.match(r"v?(\d+(?:[.-]\d+)*)", version)
    return tuple(int(x) for x in re.split(r"[.-]", m.group(1))) if m else ()


def is_dev_version(language: str, version: str | None) -> bool:
    if not version:
        return False
    parts = numeric(version)
    if language == "r":
        return len(parts) >= 4 and parts[3] >= DEV_R
    return bool(re.search(r"\.dev\d*$", version, re.IGNORECASE))


def has_prerelease(language: str, version: str | None) -> bool:
    if not version or language != "python":
        return False
    return bool(re.search(r"(a|b|rc)\d+", version, re.IGNORECASE))


def bump(parts: tuple[int, ...], which: str) -> str:
    major, minor, patch = (list(parts) + [0, 0, 0])[:3]
    if which == "major":
        return f"{major + 1}.0.0"
    if which == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


# --- git ---------------------------------------------------------------------


def last_tag(repo: Path) -> tuple[str | None, str]:
    tags = git(repo, "tag", "--list", "--sort=-v:refname").split()
    for tag in tags:
        if re.match(r"^v?\d+(\.\d+)+", tag):
            return tag, ("v" if tag.startswith("v") else "")
    return None, "v"


def commits_since(repo: Path, tag: str | None) -> dict:
    rev = f"{tag}..HEAD" if tag else "HEAD"
    raw = git(repo, "log", "--no-merges", "--format=%s%x00%b%x1e", rev)
    counts = {"count": 0, "breaking": 0, "feat": 0, "fix": 0, "other": 0, "unconventional": 0}
    for record in raw.split("\x1e"):
        if not record.strip():
            continue
        subject, _, body = record.strip("\n").partition("\x00")
        counts["count"] += 1
        m = CONVENTIONAL.match(subject)
        if not m:
            counts["unconventional"] += 1
            continue
        if m.group("bang") or "BREAKING CHANGE:" in body or "BREAKING-CHANGE:" in body:
            counts["breaking"] += 1
        elif m.group("type") == "feat":
            counts["feat"] += 1
        elif m.group("type") == "fix":
            counts["fix"] += 1
        else:
            counts["other"] += 1
    return counts


def removed_exports(repo: Path, tag: str | None) -> list[str]:
    if not tag or not (repo / "NAMESPACE").is_file():
        return []
    diff = git(repo, "diff", f"{tag}..HEAD", "--", "NAMESPACE")
    return [line[1:].strip() for line in diff.splitlines() if line.startswith("-export")]


def version_mentions(repo: Path, version: str | None, skip: set[str]) -> tuple[list[dict], bool]:
    if not version:
        return [], False
    # git grep exits 1 when nothing matches; any other non-zero status is an error.
    out = git(repo, "grep", "-n", "-F", "-e", version, "--", ".", ok_codes=frozenset({0, 1}))
    whole = re.compile(r"(?<![\d.])" + re.escape(version) + r"(?![\d.])")
    hits = []
    for line in out.splitlines():
        path, _, rest = line.partition(":")
        if path in skip or path.endswith((".lock", "renv.lock", "uv.lock")):
            continue
        lineno, _, text = rest.partition(":")
        if not whole.search(text):
            continue
        hits.append({"file": path, "line": int(lineno), "text": text.strip()[:120]})
    truncated = len(hits) > MAX_MENTIONS
    return hits[:MAX_MENTIONS], truncated


def remote_url(repo: Path, remote: str) -> str:
    """The remote's URL, or "" without one; callers never echo it (it may carry a token)."""
    return subprocess.run(  # noqa: S603 -- read-only Git argv; no shell.
        [  # noqa: S607 -- Git intentionally resolves from PATH.
            "git",
            "-C",
            str(repo),
            "remote",
            "get-url",
            remote,
        ],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


def remote_name(repo: Path, remote: str) -> str:
    """The URL's last path segment without `.git`, else the directory name.

    `scheme://user:token@host:port` and scp-style `user@host:` go first, so no
    part of a userinfo section becomes the name, and a URL without a path after
    the host (or a segment still holding `@`) names the directory instead.
    """
    path = REMOTE_HOST.sub("", remote_url(repo, remote)).rstrip("/")
    name = path.rsplit("/", 1)[-1].removesuffix(".git")
    return name if name and "@" not in name else repo.name


def forge(repo: Path, remote: str) -> str:
    """Classify the remote's host."""
    url = remote_url(repo, remote).lower()
    if not url:
        return "none"
    if "github" in url:
        return "github"
    if "gitlab" in url:
        return "gitlab"
    # dev.azure.com, legacy *.visualstudio.com, and on-prem Azure DevOps Server
    # (any host, but HTTPS paths always contain /_git/).
    if re.search(r"dev\.azure\.com|visualstudio\.com|/_git/", url):
        return "azure"
    return "unknown"


def shallow_notes(repo: Path) -> list[str]:
    if git(repo, "rev-parse", "--is-shallow-repository").strip() != "true":
        return []
    return ["shallow clone: commits_since_tag counts only the fetched history"]


def missing_marker(pkg: dict) -> tuple[str, str]:
    """The state and problem when the version source or the changelog is missing."""
    if pkg["source"] is None:
        return "unversioned", (
            "no DESCRIPTION, pyproject.toml [project] or VERSION found: "
            "create VERSION and CHANGELOG.md per references/generic.md"
        )
    return "mismatch", f"{pkg['changelog']} not found"


def next_version(
    state: str, base: tuple[int, ...], which: str | None
) -> tuple[str | None, str | None]:
    """The bump and version to suggest; a first release without a tag starts at 0.1.0."""
    if state == "unversioned" and not base:
        return "initial", "0.1.0"
    return which, (bump(base, which) if which else None)


# --- main --------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="release_state.py",
        description="Report the release state of an R, Python or generic project as JSON.",
        epilog=(
            "examples:\n"
            "  release_state.py\n"
            "  release_state.py --repo ~/pkg --section 1.2.0 > notes.md\n"
            "exit: 0 ok | 1 usage | 2 no or bad package marker | 3 mismatch | 4 git"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo", default=".", help="package root (default: cwd)")
    parser.add_argument(
        "--language", choices=["r", "python", "generic"], help="pick when several exist"
    )
    parser.add_argument(
        "--section", metavar="VERSION", help="print that changelog section as Markdown and exit"
    )
    parser.add_argument("--remote", default="origin", help="remote whose host sets `forge`")
    parser.add_argument("--output", metavar="FILE", help="write the JSON here instead of stdout")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    if not repo.is_dir():
        usage_error(f"not a directory: {repo}")
    git(repo, "rev-parse", "--verify", "HEAD")

    pkg = detect(repo, args.language, remote_name(repo, args.remote))
    language, package, version = pkg["language"], pkg["package"], pkg["version"]

    if args.section:
        text = section(repo, language, args.section)
        if text is None:
            print(f"error: no {pkg['changelog']} section for {args.section}", file=sys.stderr)
            sys.exit(3)
        sys.stdout.write(text)
        return

    changelog = read_changelog(repo, language, package)
    tag, prefix = last_tag(repo)
    tag_version = tag.lstrip("v") if tag else None
    head_tags = git(repo, "tag", "--points-at", "HEAD").split()
    counts = commits_since(repo, tag)
    exports_gone = removed_exports(repo, tag)
    mentions, mentions_truncated = version_mentions(
        repo, version, {pkg["source"], pkg["changelog"], "NEWS.md", "CHANGELOG.md"}
    )

    problems: list[str] = []
    notes = shallow_notes(repo)
    dynamic = bool(pkg.get("dynamic_version"))
    if dynamic:
        problems.append(
            "version is dynamic in pyproject.toml: the tag is the version source, "
            "uv version cannot bump it; the changelog heading stands in for the declared version"
        )
        if changelog and changelog.get("version"):
            version = changelog["version"]
    dev = is_dev_version(language, version) or bool(
        changelog and changelog.get("development_heading")
    )
    if changelog is None or pkg["source"] is None:
        state, problem = missing_marker(pkg)
        problems.append(problem)
    elif dev:
        state = "development"
    elif changelog["version"] is None or (
        normalize_python(changelog["version"]) != normalize_python(version)
        if language == "python"
        else numeric(changelog["version"]) != numeric(version)
    ):
        problems.append(
            f"{pkg['source']} says {version} but the top {pkg['changelog']} "
            f"heading says {changelog['version']}"
        )
        state = "mismatch"
    elif version and tag_exact(repo, f"{prefix}{version}"):
        state = "released"
        if not head_tags:
            problems.append(
                f"{version} is already tagged as {prefix}{version} "
                "and HEAD is not that commit: bump before releasing"
            )
    elif changelog["entries"] == 0:
        problems.append(f"top {pkg['changelog']} heading {changelog['version']} has no entries")
        state = "open-heading"
    else:
        state = "consistent"

    base = numeric(version or tag_version)
    if counts["breaking"] or exports_gone:
        which = "minor" if base and base[0] == 0 else "major"
    elif counts["feat"]:
        which = "minor"
    elif counts["count"]:
        which = "patch"
    else:
        which = None
    if state == "development" and which is None:
        which = "patch"
    which, suggested = next_version(state, base, which)
    if state in ("consistent", "open-heading") and which and numeric(suggested) <= base:
        suggested = version
    if has_prerelease(language, version):
        notes.append(f"{version} is a pre-release; a final release drops the suffix")
        which = "stable"
        suggested = pep440_release(version) or ".".join(
            str(x) for x in (list(base) + [0, 0, 0])[:3]
        )
    elif language == "python" and is_dev_version(language, version):
        which = "stable"
        suggested = pep440_release(version) or ".".join(
            str(x) for x in (list(base) + [0, 0, 0])[:3]
        )

    report = {
        "language": language,
        "package": package,
        "version": version,
        "version_source": "changelog heading (dynamic version)" if dynamic else pkg["source"],
        "state": state,
        "forge": forge(repo, args.remote),
        "changelog": changelog,
        "last_tag": tag,
        "last_tag_version": tag_version,
        "tag_prefix": prefix,
        "head_tags": head_tags,
        "commits_since_tag": counts,
        "removed_exports": exports_gone,
        "suggested_bump": which,
        "suggested_version": suggested,
        "version_mentions": mentions,
        "mentions_truncated": mentions_truncated,
        "problems": problems,
        "notes": notes,
    }
    text = json.dumps(report, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(text)
    sys.exit(3 if state == "mismatch" else 0)


if __name__ == "__main__":
    main()
