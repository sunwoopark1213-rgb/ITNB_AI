#!/usr/bin/env bash
# Set COMPOSE_FILE exactly as used at deploy time. Quiesce writes first.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${COMPOSE_FILE:?Specify the active compose file(s)}"
dir="${BACKUP_ROOT:-$HOME/itnb-backups}/$(date +%Y%m%d-%H%M%S)-$$"
mkdir -p "$dir"
docker compose exec -T backend python -c 'from app.validator import root; assert root().is_dir()'
docker compose exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$dir/db.dump"
docker compose exec -T backend tar -C /data/files -cf - . > "$dir/files.tar"
(cd "$dir" && sha256sum db.dump files.tar > SHA256SUMS)
bash scripts/verify-backup.sh "$dir"
