#!/bin/sh
# Lint, then run ten independent groups of tests side by side. Fails if any group fails.
cd "$(dirname "$0")/.." || exit 1
uv run ruff check --output-format concise backend || exit 1
uv run ruff format --check --quiet backend || { echo "Run: uv run ruff format backend"; exit 1; }
groups=""
named=""
group() { uv run pytest -q "$@" & groups="$groups $!"; }
# The tests in these files. The last group leaves them out.
of() {
  files=""
  for name in "$@"; do
    files="$files backend/tests/test_$name.py"
    named="$named --ignore=backend/tests/test_$name.py"
  done
  group -m db $files
}
group -m "not db and not live"
of api
of edits
of runs failures
of security workers
of google_client google_oauth google_sync google_reviews
of google_expiry google_figures
group -m db backend/tests/test_google_publish.py -k "post or offer or website or busy or clear_no"
group -m db backend/tests/test_google_publish.py -k "not (post or offer or website or busy or clear_no)"
# Everything else that needs the database, so a new file is never missed.
group -m db $named --ignore=backend/tests/test_google_publish.py
status=0
for pid in $groups; do wait "$pid" || status=1; done
exit $status
