"""End-to-end tests for the doc link and anchor gate.

Each test builds a fixture repository with tracked docs, runs the gate's entry
point against it with --root, and asserts on the exit code and the reported lines.
"""

import subprocess
from pathlib import Path

import check_doc_links


def write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def git(root: Path, *args: str) -> None:
    subprocess.run(  # noqa: S603 -- test drives a scratch repo with argv; no shell.
        ["git", "-C", str(root), *args],  # noqa: S607 -- Git resolves from PATH.
        check=True,
    )


def track(root: Path) -> None:
    git(root, "init", "-q")
    git(root, "add", "-A")


def test_links_to_files_headings_and_aliases_pass(tmp_path, capsys):
    write(
        tmp_path,
        "docs/install.md",
        "# Install\n\n## Shared instructions (`--instructions`)\n\n"
        "## Notes\n\n## Notes\n\n"
        '<a id="old-name"></a>\n\n## New name\n\n'
        "See [notes](#notes-1) and [the script](../scripts/tool.py#L3).\n",
    )
    write(tmp_path, "scripts/tool.py", "x = 1\n")
    write(
        tmp_path,
        "README.md",
        "Read [install](docs/install.md#shared-instructions---instructions), "
        "[the old anchor](docs/install.md#old-name), [docs](docs/), "
        "[a site](https://example.com/x#y) and [root](/README.md).\n",
    )
    track(tmp_path)

    assert check_doc_links.main(["--root", str(tmp_path)]) == 0
    assert "doc links ok (2 docs)" in capsys.readouterr().out


def test_missing_files_and_anchors_fail_with_file_and_line(tmp_path, assert_exit_cause):
    write(tmp_path, "docs/usage.md", "# Usage\n\n## Guards\n")
    write(
        tmp_path,
        "docs/README.md",
        "Map.\n\n- [usage](usage.md#guards)\n- [gone](gone.md)\n- [renamed](usage.md#routers)\n"
        "- [self](#nowhere)\n",
    )
    track(tmp_path)

    _, err = assert_exit_cause(check_doc_links.main(["--root", str(tmp_path)]), 1)

    assert "broken doc links: 3 in 2 docs" in err
    assert "docs/README.md:4: gone.md" in err
    assert "docs/README.md:5: usage.md#routers" in err
    assert "docs/README.md:6: #nowhere" in err
    assert '<a id="old-anchor"></a>' in err


def test_an_alias_shown_as_code_is_no_anchor(tmp_path):
    page = write(
        tmp_path,
        "docs/conventions.md",
        '# Conventions\n\nKeep it as `<a id="old-anchor"></a>` above the heading.\n'
        '<a id="real-alias"></a>\n',
    )

    assert check_doc_links.anchors(page) == {"conventions", "real-alias"}


def test_links_in_code_fixtures_and_untracked_files_are_ignored(tmp_path, capsys):
    write(
        tmp_path,
        "docs/guide.md",
        "# Guide\n\nRun `[x](gone.md)`.\n\n```markdown\n[y](missing.md)\n```\n",
    )
    write(tmp_path, "docs/evals/fixtures/case/input.md", "[z](absent.md)\n")
    track(tmp_path)
    write(tmp_path, "docs/draft.md", "[w](nothing.md)\n")

    assert check_doc_links.main(["--root", str(tmp_path)]) == 0
    assert "doc links ok (1 docs)" in capsys.readouterr().out


def test_unknown_argument_is_a_usage_error(tmp_path, assert_exit_cause):
    _, err = assert_exit_cause(check_doc_links.main(["--bogus"]), 2)
    assert "unknown argument: --bogus" in err


def test_the_repository_docs_resolve(capsys):
    assert check_doc_links.main([]) == 0
    assert "doc links ok" in capsys.readouterr().out
