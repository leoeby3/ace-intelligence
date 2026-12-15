#!/usr/bin/env bash
# One run of the always-on ACE bot (used by .github/workflows/ace-bot.yml; also works on any server).
#   tick      collectors that are due: news, fixtures -> grade -> forecast, weather, venues, availability
#   retrain   weekly: refresh results, features, external data, walk-forward backtest, train (promotion gate),
#             research programme, forecast
#   bootstrap first run / lost state: build everything from the public sources
# State lives in $STATE_DIR (database dump + artifacts + raw-data cache) between runs.
# PG_EXEC is the command prefix that runs Postgres client tools against the database (e.g. "docker exec -i ID").
set -euo pipefail
MODE="${1:-tick}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE_DIR="${STATE_DIR:-$ROOT/state}"
PG_EXEC="${PG_EXEC:-}"
cd "$ROOT/backend"

restore() {
  if [[ -f "$STATE_DIR/ace.dump" ]]; then
    echo "== restoring state ($(du -sh "$STATE_DIR" | cut -f1))"
    $PG_EXEC pg_restore -U ace -d "${PGDB:-ace}" --no-owner --exit-on-error < "$STATE_DIR/ace.dump"
    [[ -f "$STATE_DIR/files.tar" ]] && tar -C "$ROOT" -xf "$STATE_DIR/files.tar"
    return 0
  fi
  return 1
}

save() {
  echo "== saving state"
  rm -rf "$STATE_DIR"; mkdir -p "$STATE_DIR"
  $PG_EXEC pg_dump -U ace -d "${PGDB:-ace}" -Fc --no-owner > "$STATE_DIR/ace.dump"
  tar -C "$ROOT" -cf "$STATE_DIR/files.tar" --exclude='artifacts/logs' --exclude='data/raw/espn' artifacts data
  du -sh "$STATE_DIR"/*
}

if ! restore; then
  echo "== no saved state: bootstrapping from public sources"
  MODE=bootstrap
fi
ace init-db   # idempotent: adds tables introduced by newer code

case "$MODE" in
  tick)
    ace crawl --once
    ;;
  retrain)
    ace retrain
    ace crawl --once
    ;;
  bootstrap)
    ace init-db
    ace retrain            # ingest, features, venues/availability, backtest, train, research, forecast
    ace crawl --job news --job fixtures
    ;;
  *) echo "unknown mode $MODE"; exit 2 ;;
esac

ace status --out "$ROOT/docs/STATUS.md"
save
