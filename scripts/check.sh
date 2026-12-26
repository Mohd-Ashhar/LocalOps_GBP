#!/bin/sh
# Lint, then run nine independent groups of tests side by side. Fails if any group fails.
cd "$(dirname "$0")/.." || exit 1
uv run ruff check --output-format concise backend || exit 1
uv run ruff format --check --quiet backend || { echo "Run: uv run ruff format backend"; exit 1; }
tests=backend/tests
groups=""
group() { uv run pytest -q "$@" & groups="$groups $!"; }
group -m "not db and not live"
group -m db $tests/test_api.py
group -m db $tests/test_edits.py
group -m db $tests/test_runs.py $tests/test_failures.py
group -m db $tests/test_security.py $tests/test_workers.py
group -m db $tests/test_google_publish.py -k "post or offer or website or busy or clear_no"
group -m db $tests/test_google_publish.py -k "not (post or offer or website or busy or clear_no)"
group -m db $tests/test_google_*.py --ignore=$tests/test_google_publish.py
# Everything else that needs the database, so a new file is never missed.
group -m db --ignore=$tests/test_api.py --ignore=$tests/test_edits.py --ignore=$tests/test_runs.py \
  --ignore=$tests/test_failures.py --ignore=$tests/test_security.py --ignore=$tests/test_workers.py \
  --ignore-glob="*/test_google_*.py"
status=0
for pid in $groups; do wait "$pid" || status=1; done
exit $status
