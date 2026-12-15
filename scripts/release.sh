#!/usr/bin/env bash
# 사용법: bash scripts/release.sh <원격 저장소 주소>
set -euo pipefail
cd "$(dirname "$0")/.."
remote="${1:?원격 저장소 주소를 입력하세요}"
git config user.name >/dev/null && git config user.email >/dev/null ||
  { echo "git config --global user.name / user.email 을 먼저 설정하세요"; exit 1; }

echo "== 1. 빌드와 의존성 고정"
docker compose up -d --build
[ -s frontend/package-lock.json ] ||
  docker compose cp frontend:/app/package-lock.json frontend/package-lock.json
[ -s backend/requirements.lock ] ||
  docker compose exec -T backend pip freeze > backend/requirements.lock
docker compose up -d --build

echo "== 2. 테스트"
bash scripts/test.sh

echo "== 3. 비밀값 검사"
[ -d .git ] || git init
git add -A
if git ls-files | grep -E '(^|/)\.env$|\.env$|\.(pem|key|dump|tar)$'; then
  echo "중단: 위 파일은 올리면 안 됩니다."; exit 1
fi
if git grep --cached -nIE 'hooks\.slack\.com/services/T[A-Z0-9]+|BEGIN [A-Z ]*PRIVATE KEY' >/dev/null; then
  echo "중단: Webhook 주소나 개인키가 포함되어 있습니다."; exit 1
fi
for name in POSTGRES_PASSWORD HIWORKS_PASSWORD; do
  value=$(sed -n "s/^$name=//p" "$HOME/.config/itnb-ai/app.env" | tr -d "\"'")
  if [ -n "$value" ] && git grep --cached -qF -- "$value"; then
    echo "중단: $name 값이 코드에 있습니다."; exit 1
  fi
done

echo "== 4. 커밋과 업로드"
git diff --cached --quiet || git commit -m "ITNB Executive AI Phase 1-9"
git branch -M main
git remote get-url origin >/dev/null 2>&1 || git remote add origin "$remote"
echo "업로드 대상: $(git remote get-url origin)"
git push -u origin main
echo "완료"