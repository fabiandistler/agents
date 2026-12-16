"""Pull request payloads of ``factory_github_fake``, as GitHub derives them.

Split from ``factory_github_fake.py`` to keep that file under the 5000-token
file budget that ``.pre-commit-config.yaml`` enforces; only the fake imports
this module.
"""

from __future__ import annotations


def diff(files: list[dict]) -> str:
    """The diff GitHub serves for a pull request that changes ``files``."""
    return "".join(f"diff --git a/{f['filename']} b/{f['filename']}\n{f['patch']}\n" for f in files)
