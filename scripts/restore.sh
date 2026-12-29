#!/usr/bin/env bash
# Restore a backup made by scripts/backup.sh. REPLACES the current database and files.
# Usage: scripts/restore.sh <backup-directory> --yes
set -euo pipefail
start="$PWD"
cd "$(dirname "$0")/.."
src="${1:?usage: scripts/restore.sh <backup-directory> --yes}"
[[ "${2:-}" == "--yes" ]] || { echo "This overwrites current data. Re-run with --yes." >&2; exit 2; }
[[ "$src" = /* ]] || src="$start/$src"
(cd "$src" && sha256sum -c SHA256SUMS)
docker compose stop web worker submission-worker scheduler
docker compose exec -T postgres pg_restore -U careerpilot -d careerpilot --clean --if-exists --no-owner --exit-on-error < "$src/database.dump"
docker compose run --rm --no-deps -T web sh -c 'find /data/private -mindepth 1 -delete && tar -C /data/private -xf -' < "$src/files.tar"
docker compose up -d web worker submission-worker scheduler
echo "Restored from $src. Review any application left in SUBMITTING before enabling automation."
