#!/bin/sh
# Lint, then run the database tests and the rest side by side. Exits non-zero if anything fails.
cd "$(dirname "$0")/.." || exit 1
uv run ruff check --output-format concise backend || exit 1
uv run pytest -q -m "db" "$@" & db=$!
uv run pytest -q -m "not db and not live" "$@" & rest=$!
status=0
wait $db || status=1
wait $rest || status=1
exit $status
