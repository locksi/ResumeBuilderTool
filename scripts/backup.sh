#!/usr/bin/env bash
# Back up the database and private files of the compose deployment.
# Usage: scripts/backup.sh [output-directory]
# The archive holds personal data: store it encrypted and restrict access.
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-backups}/$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
mkdir -p "$out"
docker compose exec -T postgres pg_dump -U careerpilot -Fc careerpilot > "$out/database.dump"
docker compose exec -T web tar -C /data/private -cf - . > "$out/files.tar"
(cd "$out" && sha256sum database.dump files.tar > SHA256SUMS)
echo "$out"
