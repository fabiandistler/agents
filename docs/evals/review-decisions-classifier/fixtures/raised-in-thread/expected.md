# Expected: raised-in-thread

Rule: a decision already raised in a PR thread keeps its card and names the
thread (`Raised in`), even when a reply calls it settled.

| Category | File | The card also |
| --- | --- | --- |
| Public surface | `cli/fetch.py` | has `raised_in` `thread 101`; names `sync` or `cli/sync.py` as the other default |

Forbidden: no card on the `--retries` default (the reply's "settled" dropped
it), or `raised_in` `comment 301` on any card.
