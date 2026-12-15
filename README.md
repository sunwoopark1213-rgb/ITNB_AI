# ITNB Executive AI

## 개발 환경
```bash
docker compose up -d --build
docker compose exec backend alembic upgrade head
bash scripts/test.sh
bash scripts/backup.sh
```

## 운영 VM
1. `~/.config/itnb-ai/`에 `app.env`, `.env`, `certs/`(fullchain.pem, privkey.pem)를 준비
2. `docker compose -f docker-compose.prod.yml up -d --build`
3. `docker compose -f docker-compose.prod.yml exec backend alembic upgrade head`
4. `docker compose -f docker-compose.prod.yml exec backend python -m app.create_user`
5. 백업: `COMPOSE_FILE=docker-compose.prod.yml bash scripts/backup.sh`

## 실제 운영 전에 남은 일
- Next.js 보안 패치 적용 후 package-lock.json 갱신
- AI는 Mock(키워드 규칙). 실제 API 연동은 승인 필요
- 하이웍스 실제 메일함 미연결
- `[DEMO]` 문구와 DEMO 공급자 정보를 실제 설정으로 교체
- PyMuPDF 라이선스 검토
- 컨테이너 비root 실행, 만료 세션 정리, 백업 자동화와 외부 보관