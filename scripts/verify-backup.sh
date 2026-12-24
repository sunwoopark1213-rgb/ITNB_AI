#!/usr/bin/env bash
# Only run on trusted backups with an isolated PostgreSQL service.
set -euo pipefail
umask 077
: "${COMPOSE_FILE:?Specify the compose file(s)}"
dir=$(realpath "${1:?backup folder}")
(cd "$dir" && sha256sum -c SHA256SUMS)
tmp=$(mktemp -d)
name="restore_$(date +%s)_$$"
db(){ docker compose exec -T db sh -c 'cmd=$1; shift; "$cmd" -U "$POSTGRES_USER" "$@"' sh "$@"; }
db createdb "$name"
trap 'db dropdb "$name"; python3 -c "import shutil,sys;shutil.rmtree(sys.argv[1])" "$tmp"' EXIT
db pg_restore --no-owner --exit-on-error -d "$name" < "$dir/db.dump"
tar --no-same-owner -xf "$dir/files.tar" -C "$tmp"
db psql -X -A -t -v ON_ERROR_STOP=1 -d "$name" -c "SELECT json_build_array(d->>'path', d->>'hash') FROM validation_runs, json_array_elements(payload->'docs') d UNION ALL SELECT json_build_array('templates/'||stored_name,sha256) FROM template_versions" |
python3 -c '
from pathlib import Path
import sys,json,hashlib
root=Path(sys.argv[1]).resolve()
n=0
for row in sys.stdin:
 path,digest=json.loads(row)
 p=(root/path).resolve()
 if not p.is_relative_to(root) or hashlib.sha256(p.read_bytes()).hexdigest()!=digest: raise SystemExit("checksum mismatch")
 n+=1
print("Verified file references:",n)
' "$tmp"
echo "Restore verification passed: $dir"
