# Factory setup wizard

For the maintainer who puts a new repository on the factory: the first step of
the [factory onboarding runbook](factory-onboarding.md), whose
[manual steps](factory-onboarding.md#manual-steps-in-order) are the fallback.

`scripts/factory-repo-setup.sh` does everything outside the caller files with
the maintainer's own `gh` login, in six stages:

1. Preconditions: `gh auth status`, the repository is reachable, and what its
   visibility means (a private repository on GitHub Free gets no ruleset).
2. Labels: the five state labels, `bug`, `enhancement`, and the pull request
   labels `do-not-merge`, `human:released` and `review:rerun` with the colour
   and description agents uses, created if missing; an existing label keeps
   its colour and description.
3. Secret: `CLAUDE_CODE_OAUTH_TOKEN` from hidden entry or `--token-file`,
   created with `claude setup-token`. The value is never printed or logged; an
   existing secret is replaced only after a confirmation. The token must be
   one word on one line (surrounding whitespace is dropped); one that does not
   start with `sk-ant-oat` is set only after a confirmation.
4. Actions allow-list: if the repository allows only selected actions, adds
   `fabiandistler/agents/.github/workflows/*` and the actions the factory
   workflows use. An unrestricted policy is left unchanged. GitHub's REST docs
   say `patterns_allowed` applies only to public repositories, so on a private
   one the wizard asks you to check the list in the repository's Actions
   settings.
5. Clicks without an API: opens the page for the Claude GitHub App and for the
   Dependabot runner type, with the path to click.
6. Verify: runs `scripts/factory_onboarding_check.py` with the `gh` login's
   token.

```bash
scripts/factory-repo-setup.sh --repo OWNER/NAME          # dry run: prints every planned write
scripts/factory-repo-setup.sh --repo OWNER/NAME --apply  # performs them, asks for the token and the clicks
```

Every stage is safe to re-run. The wizard writes no file: the caller workflows
come from the template repository or from
[Caller templates](factory-onboarding.md#caller-templates), and the callers
still need merging to the default branch (step 6 of the
[manual steps](factory-onboarding.md#manual-steps-in-order)).
