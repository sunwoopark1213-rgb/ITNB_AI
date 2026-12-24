#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export ITNB_TEST_PASSWORD
ITNB_TEST_PASSWORD=$(openssl rand -hex 32)
project=itnb-check-$(openssl rand -hex 8)
test_compose() { docker compose -f docker-compose.test.yml -p "$project" "$@"; }
trap 'test_compose down' EXIT
test_compose config --quiet
test_compose build backend
test_compose run --rm backend sh -ec "
  pip install -q 'pytest>=8,<10' 'httpx>=0.27,<1'
  alembic upgrade head
  python -m pytest -q -p no:cacheprovider tests/test_validator.py
  ENABLE_LEGACY=1 python -m pytest -q -p no:cacheprovider tests
"
