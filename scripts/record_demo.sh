#!/bin/sh
# Records docs/demo.mp4 on a throwaway copy of your local data, so your real queue is not changed.
# Needs: a finished full run, demo users, a built front end (npm run build), ffmpeg and a Claude API key.
# One edit in the video is read by Claude, which costs about $0.0002.
set -e
cd "$(dirname "$0")/.."
OUT="${1:-docs/demo.mp4}"
FROM="${DEMO_FROM_DATABASE:-localops}"
SERVER="postgresql+psycopg://localops:localops@127.0.0.1:55432"
FOLDER=$(mktemp -d)
sql() { docker compose exec -T db psql -q -U localops -d postgres -c "$1"; }

stop() {
  kill $API $WEB 2>/dev/null || true
  wait 2>/dev/null || true
  sql "DROP DATABASE IF EXISTS localops_demo WITH (FORCE)"
  rm -rf "$FOLDER"
}
trap stop EXIT

sql "DROP DATABASE IF EXISTS localops_demo WITH (FORCE)"
sql "CREATE DATABASE localops_demo"
docker compose exec -T db sh -c "pg_dump -U localops $FROM | psql -q -U localops -d localops_demo" >/dev/null
docker compose exec -T db psql -q -U localops -d localops_demo -c "UPDATE users SET name = 'Passionfruit CSM' WHERE role = 'csm'"

DATABASE_URL="$SERVER/localops_demo" ALLOWED_ORIGINS='["http://localhost:3200"]' \
  uv run uvicorn localops.api.app:app --port 8200 --log-level warning & API=$!
(cd frontend && API_URL=http://127.0.0.1:8200 exec node node_modules/next/dist/bin/next start --port 3200 >/dev/null) & WEB=$!
for address in http://127.0.0.1:8200/api/v1/health http://localhost:3200/login; do
  until curl -sf "$address" >/dev/null; do sleep 1; done
done

CSM_PASSWORD=$(grep '^DEMO_CSM_PASSWORD=' .env | cut -d= -f2-)
VIDEO=$(cd frontend && BASE=http://localhost:3200 OUT="$FOLDER" CSM_PASSWORD="$CSM_PASSWORD" node demo/record.mjs)
ffmpeg -loglevel error -y -i "$VIDEO" -c:v libx264 -crf 26 -pix_fmt yuv420p -movflags +faststart "$OUT"
echo "Saved $OUT"
