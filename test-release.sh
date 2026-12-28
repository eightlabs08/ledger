#!/usr/bin/env bash
# Release acceptance test. A fresh clone must build and pass its tests using only the
# commands in README.md, and the public page must answer 200.
#
#   LEDGER_REPO_URL   repository to clone (a local path works for a rehearsal)
#   LEDGER_PAGE_URL   public page; set the real slug here
#   LEDGER_REBUILD_WASM=1   also run the README's optional WASM rebuild
#
# Needs git, curl, and everything the README lists. It does not install Blood.
set -uo pipefail

REPO_URL=${LEDGER_REPO_URL:-https://github.com/eightlabs08/ledger}
PAGE_URL=${LEDGER_PAGE_URL:-https://theaihow.com/SLUG-NOT-SET}

work=$(mktemp -d "${TMPDIR:-/tmp}/ledger-release.XXXXXX") || exit 1
trap 'rm -rf "$work"' EXIT
trap 'exit 130' INT TERM

failed=0
fail() { printf 'FAIL %s\n' "$*" >&2; failed=1; }

# Print the sh blocks that directly follow "<!-- $1 -->" in the cloned README.
readme_blocks() {
  awk -v marker="<!-- $1 -->" '
    $0 == marker { armed = 1; next }
    armed && $0 == "```sh" { inside = 1; armed = 0; next }
    inside && $0 == "```" { inside = 0; next }
    inside { print }
    { armed = 0 }
  ' "$work/repo/README.md"
}

run_readme() {
  readme_blocks "$1" > "$work/$1.sh"
  [ -s "$work/$1.sh" ] || { fail "README has no '$1' block"; return; }
  # Drop overrides from the caller so only the README decides what runs.
  (cd "$work/repo" &&
    env -u LEDGER_CMD -u TWIN_CMD -u BLOOD_CC -u BLOOD_WASM_LD bash -euo pipefail "$work/$1.sh") ||
    fail "README '$1' commands failed"
}

# No credential helper and no prompt, so only a public repository can be cloned.
if GIT_TERMINAL_PROMPT=0 git -c credential.helper= clone --quiet "$REPO_URL" "$work/repo"; then
  run_readme release-test
  [ "${LEDGER_REBUILD_WASM:-0}" = 1 ] && run_readme wasm-rebuild
else
  fail "cannot clone $REPO_URL (not published yet?)"
fi

case $PAGE_URL in
  *SLUG-NOT-SET*) fail "page slug not set, export LEDGER_PAGE_URL" ;;
  *)
    status=$(curl -sI --max-time 30 -o /dev/null -w '%{http_code}' "$PAGE_URL")
    [ "$status" = 200 ] || fail "$PAGE_URL answered $status, expected 200"
    ;;
esac

[ "$failed" = 0 ] && echo "PASS release checks"
exit "$failed"
