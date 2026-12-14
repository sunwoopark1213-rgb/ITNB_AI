# ITNB Executive AI 진행 상황

## Phase 1
- 백엔드(FastAPI), PostgreSQL, Alembic (0001, 0002)
- 로그인, 세션, 권한(admin/executive/staff), 실패 잠금, 감사로그
- Next.js 로그인 화면과 대시보드
- DEMO 계정, 인증 테스트

## 비밀값
- ~/.config/itnb-ai/app.env (DB)
- ~/.config/itnb-ai/.env (Slack)

## 남은 과제
- Next.js 보안 패치 적용 (2026-12-15 릴리스 예정)
- 감사로그 IP가 실제 접속자 IP가 아님 (Nginx 구성 시 처리)
- HTTPS와 COOKIE_SECURE=true (운영 배포 시)
- package-lock.json 등 의존성 버전 고정

## 다음 단계
- Phase 2: 고객사, 프로젝트, 업무, 일정