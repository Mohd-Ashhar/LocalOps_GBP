#!/bin/sh
# Regenerates the front end's API types from the backend. Run it after changing a route or schema.
cd "$(dirname "$0")/.." || exit 1
uv run python -c "import json; from localops.api.app import app; print(json.dumps(app.openapi(), indent=1))" > frontend/openapi.json &&
  npm --prefix frontend run --silent types
