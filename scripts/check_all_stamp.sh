# shellcheck shell=bash
# Sourced, not run: the pass stamp of check_all.sh (#954), which lets the
# pre-push hooks skip checks that just passed on the pushed tree. The caller
# sets stamp_path from stamp_location.

# The pass stamp: `<tree sha> <checks that passed>`, per worktree and outside
# the tree, at $stamp_path. stamp_path is empty outside a git checkout, where
# no run stamps or skips.
stamp_location() {
  git rev-parse --path-format=absolute --git-path check_all-pass 2>/dev/null
}

# No staged, unstaged or untracked non-ignored file. A failing git status
# counts as dirty. Ignored files are not looked at, so the skip is sound only
# for checks that read tracked content.
work_tree_clean() {
  local changes
  changes="$(git status --porcelain 2>/dev/null)" || return 1
  [ -z "$changes" ]
}

# stamp_read: set stamp_tree and stamp_checks (comma-separated) from the
# stamp; fail if there is none or its line is malformed.
stamp_read() {
  [ -n "$stamp_path" ] && [ -f "$stamp_path" ] || return 1
  local line
  IFS= read -r line <"$stamp_path" || [ -n "$line" ] || return 1
  [[ "$line" =~ ^([0-9a-f]{40}|[0-9a-f]{64})\ ([a-z0-9-]+(,[a-z0-9-]+)*)$ ]] || return 1
  stamp_tree="${BASH_REMATCH[1]}" stamp_checks="${BASH_REMATCH[2]}"
}

# stamp_covers_push CHECK...: succeed, printing the skip line, only if the
# stamp shows that every CHECK passed on the tree of HEAD, of the work tree
# and of the pushed commit.
stamp_covers_push() {
  local stamp_tree stamp_checks head_tree pushed_tree name
  stamp_read || return 1
  head_tree="$(git rev-parse -q --verify 'HEAD^{tree}')" || return 1
  [ "$stamp_tree" = "$head_tree" ] || return 1
  [ -n "${PRE_COMMIT_TO_REF:-}" ] || return 1
  pushed_tree="$(git rev-parse -q --verify "${PRE_COMMIT_TO_REF}^{tree}")" || return 1
  [ "$stamp_tree" = "$pushed_tree" ] || return 1
  work_tree_clean || return 1
  for name in "$@"; do
    case ",$stamp_checks," in *",$name,"*) ;; *) return 1 ;; esac
  done
  echo "skipped: tree $stamp_tree passed $stamp_checks ($stamp_path)"
}

# stamp_reset: remove the stamp and record HEAD and whether the work tree is
# clean, so that only a run that meets every stamp condition leaves one.
stamp_reset() {
  start_head="" start_clean=""
  [ -n "$stamp_path" ] || return 0
  rm -f "${stamp_path:?}"
  start_head="$(git rev-parse -q --verify HEAD)"
  if work_tree_clean; then start_clean=1; fi
}

# stamp_write CHECK...: write `<HEAD tree> <CHECKs>` if stamp_reset found a
# clean work tree, HEAD has not moved since and the work tree is still clean.
# A check that rewrote a file or moved HEAD leaves no stamp: the tree that
# passed is then not the one in HEAD. With no CHECK it writes nothing.
stamp_write() {
  [ -n "$start_clean" ] && [ -n "$start_head" ] && [ $# -gt 0 ] || return 0
  [ "$(git rev-parse -q --verify HEAD)" = "$start_head" ] && work_tree_clean || return 0
  local stamp_tmp="$stamp_path.$$"
  printf '%s %s\n' "$(git rev-parse 'HEAD^{tree}')" "$(
    IFS=,
    echo "$*"
  )" >"${stamp_tmp:?}" && mv -f "${stamp_tmp:?}" "${stamp_path:?}"
}
