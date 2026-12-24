#!/bin/sh
# Lint, then run three independent groups of tests side by side. Fails if any group fails.
cd "$(dirname "$0")/.." || exit 1
uv run ruff check --output-format concise backend || exit 1
uv run pytest -q -m "not db and not live" & rules=$!
uv run pytest -q -m db backend/tests/test_api.py & api=$!
uv run pytest -q -m db --ignore=backend/tests/test_api.py & runs=$!
status=0
for group in $rules $api $runs; do wait "$group" || status=1; done
exit $status
