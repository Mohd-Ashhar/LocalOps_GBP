#!/bin/sh
# Lint, then run five independent groups of tests side by side. Fails if any group fails.
cd "$(dirname "$0")/.." || exit 1
uv run ruff check --output-format concise backend || exit 1
uv run ruff format --check --quiet backend || { echo "Run: uv run ruff format backend"; exit 1; }
tests=backend/tests
uv run pytest -q -m "not db and not live" & rules=$!
uv run pytest -q -m db $tests/test_api.py & api=$!
uv run pytest -q -m db $tests/test_edits.py & edits=$!
uv run pytest -q -m db $tests/test_runs.py $tests/test_failures.py & runs=$!
# Everything else that needs the database, so a new file is never missed.
uv run pytest -q -m db --ignore=$tests/test_api.py --ignore=$tests/test_edits.py \
  --ignore=$tests/test_runs.py --ignore=$tests/test_failures.py & rest=$!
status=0
for group in $rules $api $edits $runs $rest; do wait "$group" || status=1; done
exit $status
