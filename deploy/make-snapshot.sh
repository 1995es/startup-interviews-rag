#!/usr/bin/env bash
# Makes a snapshot of the local collection and downloads it to
# deploy/itnig_chunks.snapshot (docs/deployment.md, "Move the index").
set -euo pipefail

QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"
COLLECTION="${COLLECTION:-itnig_chunks}"
OUT="$(dirname "$0")/${COLLECTION}.snapshot"

name=$(curl -fsS -X POST "$QDRANT_URL/collections/$COLLECTION/snapshots?wait=true" |
  python3 -c "import json, sys; print(json.load(sys.stdin)['result']['name'])")
curl -fsS -o "$OUT" "$QDRANT_URL/collections/$COLLECTION/snapshots/$name"
curl -fsS -X DELETE "$QDRANT_URL/collections/$COLLECTION/snapshots/$name" > /dev/null
echo "snapshot: $OUT ($(du -h "$OUT" | cut -f1))"
