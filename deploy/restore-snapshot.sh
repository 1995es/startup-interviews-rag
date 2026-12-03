#!/usr/bin/env bash
# Restores deploy/itnig_chunks.snapshot into the Qdrant of compose.yaml
# (docs/deployment.md, "Move the index"). The collection gets the points of
# the snapshot; its old points are removed.
set -euo pipefail

cd "$(dirname "$0")"
COLLECTION="${COLLECTION:-itnig_chunks}"
FILE="${COLLECTION}.snapshot"
compose="docker compose -f compose.yaml"

$compose cp "$FILE" "qdrant:/qdrant/snapshots/$FILE"
# Qdrant publishes no port, so the request goes from the API container.
$compose exec -T api python - "$COLLECTION" "$FILE" <<'PY'
import json, sys, urllib.request

collection, file = sys.argv[1], sys.argv[2]
request = urllib.request.Request(
    f"http://qdrant:6333/collections/{collection}/snapshots/recover?wait=true",
    data=json.dumps({"location": f"file:///qdrant/snapshots/{file}"}).encode(),
    headers={"content-type": "application/json"},
    method="PUT",
)
print(urllib.request.urlopen(request, timeout=600).read().decode())
with urllib.request.urlopen(f"http://qdrant:6333/collections/{collection}") as response:
    print("points:", json.load(response)["result"]["points_count"])
PY
