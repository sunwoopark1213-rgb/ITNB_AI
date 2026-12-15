#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
dir="$HOME/itnb-backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$dir"

docker compose exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$dir/db.dump"
docker compose exec -T backend tar -C /data/files -cf - . > "$dir/files.tar"

# 임시 DB(itnb_restore)에 복원해 백업이 쓸 수 있는지 확인
docker compose exec -T db sh -c 'dropdb --if-exists -U "$POSTGRES_USER" itnb_restore && createdb -U "$POSTGRES_USER" itnb_restore'
docker compose exec -T db sh -c 'pg_restore --exit-on-error -U "$POSTGRES_USER" -d itnb_restore' < "$dir/db.dump"
echo -n "복원된 계정 수: "
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d itnb_restore -tAc "select count(*) from users"'
docker compose exec -T db sh -c 'dropdb -U "$POSTGRES_USER" itnb_restore'
tar -tf "$dir/files.tar" > /dev/null
echo "백업 완료: $dir"