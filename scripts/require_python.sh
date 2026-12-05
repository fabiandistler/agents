# shellcheck shell=bash
# Sourced, not run: the minimum interpreter for this repo's checks, kept in
# one place for check_all.sh and the Bats suites. The pytest suite and the
# Bats suites parse TOML with tomllib, which needs Python 3.11.

# The names resolve_python tries in order when PYTHON is unset. python3 comes
# first, so a host whose python3 already qualifies (CI, an active venv) keeps
# it; the versioned names cover hosts whose python3 is older (RHEL 9 ships 3.9
# with python3.12 next to it).
PYTHON_CANDIDATES=(python3 python3.14 python3.13 python3.12 python3.11)

# python_is_supported INTERPRETER: succeed if INTERPRETER runs and is 3.11+.
python_is_supported() {
  "$1" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1
}

# resolve_python: print the interpreter the checks use. A set PYTHON wins
# unchecked, so require_python reports a bad one instead of silently replacing
# it. Unset: the first supported PYTHON_CANDIDATES name on PATH, then the
# interpreter `uv python find` reports if uv is installed (it never downloads
# one). With none, it prints python3, which require_python then rejects.
resolve_python() {
  if [ -n "${PYTHON:-}" ]; then
    printf '%s\n' "$PYTHON"
    return
  fi
  local candidate
  for candidate in "${PYTHON_CANDIDATES[@]}"; do
    if python_is_supported "$candidate"; then
      printf '%s\n' "$candidate"
      return
    fi
  done
  if command -v uv >/dev/null 2>&1 &&
    candidate="$(uv python find '>=3.11' 2>/dev/null)" &&
    python_is_supported "$candidate"; then
    printf '%s\n' "$candidate"
    return
  fi
  echo python3
}

# require_python CALLER INTERPRETER: return 1 with one stderr line if
# INTERPRETER is missing or older than 3.11, so an old system python3 stops
# the run up front instead of failing, or passing, deep inside a check. The
# line names the variable, the accepted versions and, when PYTHON was unset,
# what resolve_python tried, because `git push` shows a failed pre-push hook
# only as `failed to push some refs`.
require_python() {
  python_is_supported "$2" && return 0
  if [ -n "${PYTHON:-}" ]; then
    echo "$1: PYTHON=$2 is missing or older than 3.11 (needs tomllib); set PYTHON to a Python 3.11 or newer interpreter, e.g. PYTHON=python3.12" >&2
  else
    echo "$1: no Python 3.11 or newer found (tried ${PYTHON_CANDIDATES[*]} on PATH and \`uv python find '>=3.11'\`); install one, or set PYTHON to its path, e.g. PYTHON=/usr/bin/python3.12" >&2
  fi
  return 1
}
