#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
docker compose build backend
docker compose run --rm -e POSTGRES_DB=itnb_test \
  -v "$PWD/backend/tests:/app/tests:ro" backend \
  sh -c "pip install -q 'pytest>=8,<10' 'httpx>=0.27,<1' && alembic upgrade head && python -m pytest -q -p no:cacheprovider tests"