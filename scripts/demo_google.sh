#!/bin/sh
# The Google and AI assistant demo: an invented client, a mock of Google, and a database of its own.
# Your own data, your .env and the real Google are not touched.
#
#   sh scripts/demo_google.sh           starts everything and shows the addresses. Ctrl+C stops and deletes it
#   sh scripts/demo_google.sh record    records docs/demo_google.mp4 instead. This needs ffmpeg
#
# Needs: the database (docker compose up -d db), a built front end (npm run build), the demo passwords and a Claude API
# key in .env. Claude reads eight reviews and writes a few replies and two posts, which costs about one cent.
set -e
cd "$(dirname "$0")/.."
NAME=localops_google_demo
FOLDER=$(mktemp -d)
WEB=http://localhost:3300
sql() { docker compose exec -T db psql -q -U localops -d postgres -c "$1"; }

stop() {
  trap - EXIT INT TERM
  kill $PIDS 2>/dev/null || true
  wait 2>/dev/null || true
  sql "DROP DATABASE IF EXISTS $NAME WITH (FORCE)"
  rm -rf "$FOLDER"
}
trap stop EXIT
trap 'exit 0' INT TERM

export DATABASE_URL="postgresql+psycopg://localops:localops@127.0.0.1:55432/$NAME"
export ALLOWED_ORIGINS="[\"$WEB\"]" WEB_URL="$WEB" MCP_URL="http://127.0.0.1:8302/mcp"
export GOOGLE_MODE=mock GOOGLE_CLIENT_ID=mock-client GOOGLE_CLIENT_SECRET=mock-secret
export GOOGLE_REDIRECT_URL="$WEB/api/v1/google/callback"
export GOOGLE_MOCK_URL=http://127.0.0.1:8301 GOOGLE_MOCK_BROWSER_URL=http://127.0.0.1:8301
GOOGLE_TOKEN_KEY=$(uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
export GOOGLE_TOKEN_KEY

sql "DROP DATABASE IF EXISTS $NAME WITH (FORCE)"
sql "CREATE DATABASE $NAME"
uv run alembic upgrade head 2>/dev/null
# The invented client, with an offer that runs this week.
uv run python - "$FOLDER/client.yaml" <<'PYTHON'
import sys
from datetime import date, timedelta
from pathlib import Path

import yaml

client = yaml.safe_load(Path("backend/mock_google/demo_client.yaml").read_text())
client["offers"] = [
    {
        "offer_id": "DEMO-O1",
        "location_ids": ["DEMO-1", "DEMO-2"],
        "title": "Winter tea week",
        "details": "Up to 20% off selected winter teas.",
        "start_date": date.today(),
        "end_date": date.today() + timedelta(days=6),
    }
]
Path(sys.argv[1]).write_text(yaml.safe_dump(client))
PYTHON
uv run localops add-client "$FOLDER/client.yaml" >/dev/null 2>&1
uv run localops seed-users >/dev/null 2>&1

PIDS=""
start() { "$@" >>"$FOLDER/log" 2>&1 & PIDS="$PIDS $!"; }
start env PYTHONPATH=backend PORT=8301 uv run python -m mock_google
start uv run uvicorn localops.api.app:app --port 8300 --log-level warning
start uv run localops mcp --port 8302
# The same worker, but it asks after a few seconds whether Google shows a reply. Normally it waits a minute or more.
start uv run python -c '
from localops.settings import load_config
load_config("google")["publishing"]["see_result_after_minutes"] = [0.05]
from localops.cli import app
app(["worker"])'
start env API_URL=http://127.0.0.1:8300 sh -c 'cd frontend && exec node node_modules/next/dist/bin/next start --port 3300'
for address in http://127.0.0.1:8300/api/v1/health http://127.0.0.1:8302/health "$WEB/login"; do
  tries=0
  until curl -sf "$address" >/dev/null; do
    tries=$((tries + 1))
    [ $tries -lt 60 ] || { tail -20 "$FOLDER/log"; echo "Nothing answers at $address"; exit 1; }
    sleep 1
  done
done

if [ "$1" != record ]; then
  echo "LocalOps    $WEB    admin@localops.example, with DEMO_ADMIN_PASSWORD from .env"
  echo "MCP server  $MCP_URL    create an access token under Your account"
  echo "Start under Clients, with Connect to Google. Ctrl+C stops the demo and deletes its database."
  wait
  exit
fi
OUT="${2:-docs/demo_google.mp4}"
ADMIN_PASSWORD=$(grep '^DEMO_ADMIN_PASSWORD=' .env | cut -d= -f2-)
VIDEO=$(cd frontend && BASE="$WEB" OUT="$FOLDER" ADMIN_PASSWORD="$ADMIN_PASSWORD" node demo/record_google.mjs)
ffmpeg -loglevel error -y -i "$VIDEO" -c:v libx264 -crf 26 -pix_fmt yuv420p -movflags +faststart "$OUT"
echo "Saved $OUT"
docker compose exec -T db psql -U localops -d $NAME -Atc \
  "SELECT count(*) || ' AI calls, about \$' || round(sum(estimated_cost_usd), 4) FROM llm_calls"
