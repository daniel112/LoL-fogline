#!/bin/sh
# Fails if any GRID data or derived data is tracked or staged. Run before every push.
hits=$( { git ls-files; git diff --cached --name-only; } | sort -u \
  | grep -Ei '\.(zst|jsonl|parquet|sqlite|db|duckdb|csv)$|stl-hackathon-2026-grid-starter|^generated/|^web/public/(data|team-logos|player-photos|map|champions)/|(^|/)\.env(\.[a-z]+)?$' \
  | grep -v '\.env\.example$')
if [ -n "$hits" ]; then
  echo "Data or secret files are tracked or staged (never commit GRID data or derived data):"
  echo "$hits"
  exit 1
fi
echo "OK: no data or secret files tracked or staged."
