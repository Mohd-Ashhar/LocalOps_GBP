#!/bin/sh
# Lint, then every backend test, in groups of files that run side by side. Fails if any group fails.
# JOBS is how many groups run at once. Each one has its own database and needs about 200 MB of memory.
cd "$(dirname "$0")/.." || exit 1
uv run ruff check --output-format concise backend || exit 1
uv run ruff format --check --quiet backend || { echo "Run: uv run ruff format backend"; exit 1; }

all_posts="post or offer or website or busy or clear_no"
named=""
groups=""
# One group, as the arguments for pytest.
group() { groups="$groups$*
"; }
# The database tests in these files. The last group leaves them out.
of() {
  files=""
  for name in "$@"; do
    files="$files backend/tests/test_$name.py"
    named="$named --ignore=backend/tests/test_$name.py"
  done
  group -m db $files
}
# The longest first, so that none of them is left over at the end.
of mcp
group -m db backend/tests/test_google_publish.py -k "'not ($all_posts)'"
group -m db backend/tests/test_google_publish.py -k "'$all_posts'"
of google_client google_oauth google_sync google_reviews
of runs failures
of edits
of google_expiry google_figures
of security workers
of confirmations permissions
of api
group -m "'not db and not live'"
# Everything else that needs the database, so a new file is never missed.
group -m db $named --ignore=backend/tests/test_google_publish.py

# Each group prints its result in one piece when it ends.
printf %s "$groups" | tr '\n' '\0' | xargs -0 -n 1 -P "${JOBS:-6}" sh -c '
  eval "set -- $1"
  said=$(uv run pytest -q "$@" 2>&1)
  status=$?
  echo "$said"
  exit $status
' group
