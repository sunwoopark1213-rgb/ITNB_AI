#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
docker compose build backend
docker compose run --rm -e ENABLE_LEGACY=1 -e POSTGRES_DB=itnb_test \
  -e SLACK_ENABLED=false -e SLACK_WEBHOOK_URL= \
  -v "$PWD/backend/tests:/app/tests:ro" backend \
  sh -c "pip install -q 'pytest>=8,<10' 'httpx>=0.27,<1' && alembic upgrade head && python -m pytest -q -p no:cacheprovider tests"