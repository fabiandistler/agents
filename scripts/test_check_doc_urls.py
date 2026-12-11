"""End-to-end tests for the docs URL list gate.

Each test builds a fixture repository with tracked docs, runs the gate's entry
point against it with --root, and asserts on the exit code, the reported lines
and the written list.
"""

import subprocess
from pathlib import Path

import check_doc_links
import check_doc_urls


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def track(root: Path) -> None:
    for args in (("init", "-q"), ("add", "-A")):
        subprocess.run(  # noqa: S603 -- test drives a scratch repo with argv; no shell.
            ["git", "-C", str(root), *args],  # noqa: S607 -- Git resolves from PATH.
            check=True,
        )


def fixture(root: Path) -> None:
    write(root, "README.md", "# Agents\n\n## Quick start\n")
    write(root, "docs/install.md", "# Installing\n\n## Verify the install\n")
    write(root, "docs/adr/0001-x.md", "# ADR\n")
    write(root, "docs/wiki/index.md", "# Wiki\n")
    track(root)


def test_write_lists_every_page_and_anchor_outside_the_wiki(tmp_path, capsys):
    fixture(tmp_path)

    assert check_doc_urls.main(["--write", "--root", str(tmp_path)]) == 0

    lines = (tmp_path / "docs" / "urls.txt").read_text(encoding="utf-8").splitlines()
    assert lines[1:] == [
        "README.md",
        "README.md#agents",
        "README.md#quick-start",
        "docs/adr/0001-x.md",
        "docs/adr/0001-x.md#adr",
        "docs/install.md",
        "docs/install.md#installing",
        "docs/install.md#verify-the-install",
    ]
    assert check_doc_urls.main(["--root", str(tmp_path)]) == 0
    assert "doc URLs ok (8 URLs)" in capsys.readouterr().out


def test_a_renamed_heading_or_moved_page_fails_until_it_keeps_its_url(tmp_path, assert_exit_cause):
    fixture(tmp_path)
    check_doc_urls.main(["--write", "--root", str(tmp_path)])
    write(tmp_path, "docs/install.md", "# Installing\n\n## Check the install\n")
    (tmp_path / "README.md").rename(tmp_path / "INDEX.md")
    track(tmp_path)
    check_doc_links.anchors.cache_clear()

    _, err = assert_exit_cause(check_doc_urls.main(["--root", str(tmp_path)]), 1)

    assert "README.md: page gone; keep it as a stub" in err
    assert "README.md#agents" not in err
    assert (
        'docs/install.md#verify-the-install: anchor gone; put <a id="verify-the-install"></a>'
        in err
    )
    assert "docs/install.md#check-the-install: not in docs/urls.txt; run --write" in err
    check_doc_urls.main(["--write", "--root", str(tmp_path)])
    assert check_doc_urls.main(["--root", str(tmp_path)]) == 1

    write(
        tmp_path,
        "docs/install.md",
        '# Installing\n\n<a id="verify-the-install"></a>\n\n## Check the install\n',
    )
    write(tmp_path, "README.md", "# Agents\n\n## Quick start\n\nMoved to [INDEX](INDEX.md).\n")
    track(tmp_path)
    check_doc_links.anchors.cache_clear()
    check_doc_urls.main(["--write", "--root", str(tmp_path)])
    assert check_doc_urls.main(["--root", str(tmp_path)]) == 0


ADR_0024 = "docs/adr/0024-review-rework-retro-on-opus.md"


def test_a_renamed_adr_heading_fails_and_names_its_url(tmp_path, assert_exit_cause):
    """REQ-001: an ADR anchor in the list that the ADR no longer has fails the check."""
    fixture(tmp_path)
    write(tmp_path, ADR_0024, "# ADR 0024\n\n## Status\n\n## Context\n\nWhy.\n")
    track(tmp_path)
    check_doc_urls.main(["--write", "--root", str(tmp_path)])
    listed = (tmp_path / "docs" / "urls.txt").read_text(encoding="utf-8").splitlines()
    assert f"{ADR_0024}#context" in listed
    write(tmp_path, ADR_0024, "# ADR 0024\n\n## Status\n\n## Background\n\nWhy.\n")
    track(tmp_path)
    check_doc_links.anchors.cache_clear()

    _, err = assert_exit_cause(check_doc_urls.main(["--root", str(tmp_path)]), 1)

    assert f"{ADR_0024}#context: anchor gone" in err


def test_a_new_adr_fails_until_write_lists_it(tmp_path, assert_exit_cause):
    """REQ-001: a new ADR file is not exempt; --write lists it."""
    fixture(tmp_path)
    check_doc_urls.main(["--write", "--root", str(tmp_path)])
    write(tmp_path, "docs/adr/0002-y.md", "# ADR 0002\n\n## Decision\n")
    track(tmp_path)

    _, err = assert_exit_cause(check_doc_urls.main(["--root", str(tmp_path)]), 1)

    assert "docs/adr/0002-y.md: not in docs/urls.txt; run --write" in err
    assert check_doc_urls.main(["--write", "--root", str(tmp_path)]) == 0
    assert check_doc_urls.main(["--root", str(tmp_path)]) == 0


def test_a_new_wiki_page_leaves_the_check_and_the_list_alone(tmp_path):
    """REQ-002: docs/wiki/ stays out of the list for good."""
    fixture(tmp_path)
    check_doc_urls.main(["--write", "--root", str(tmp_path)])
    url_list = tmp_path / "docs" / "urls.txt"
    before = url_list.read_text(encoding="utf-8")
    assert check_doc_urls.main(["--root", str(tmp_path)]) == 0
    write(
        tmp_path,
        "docs/wiki/decisions/2026-12-11-new.md",
        "# New decision\n\n## Why\n",
    )
    track(tmp_path)

    assert check_doc_urls.main(["--root", str(tmp_path)]) == 0
    assert url_list.read_text(encoding="utf-8") == before


def test_unknown_argument_is_a_usage_error(tmp_path, assert_exit_cause):
    assert_exit_cause(check_doc_urls.main(["--root", str(tmp_path), "--fix"]), 2)


def test_the_repository_list_is_current(capsys):
    assert check_doc_urls.main([]) == 0
