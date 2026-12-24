# 개발·검증 안내

## Docker 없이 실행하기

Linux 또는 WSL, Python 3.12, Node.js 24, 로컬 PostgreSQL 17을 사용합니다. DB 관리자가 전용 계정과 소유 DB를 준비해야 합니다. PostgreSQL이 다른 호스트라면 암호화 및 방화벽을 먼저 구성합니다. 저장소 루트에서 시작합니다.

~~~bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -c requirements.lock
export POSTGRES_HOST=127.0.0.1 POSTGRES_PORT=5432
export POSTGRES_USER=itnb POSTGRES_DB=itnb_dev
read -rs -p "DB password " POSTGRES_PASSWORD
export POSTGRES_PASSWORD
export FILES_DIR="$HOME/itnb-dev-files" SLACK_ENABLED=false ENABLE_LEGACY=0
mkdir -p "$FILES_DIR"
alembic upgrade head
python -m app.create_user
uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

별도 터미널에서 프론트엔드를 시작합니다. API 주소는 **빌드 전에** 설정합니다.

~~~bash
cd frontend
export INTERNAL_API_ORIGIN=http://127.0.0.1:8000
npm ci
npm run build
npm run start -- -H 127.0.0.1 -p 3000
~~~

http://127.0.0.1:3000 에서 확인합니다. 운영용 컨테이너의 기본 주소는 내부 서비스 backend:8000입니다. ARM64에서는 Python 패키지 휠과 Next.js 네이티브 모듈 호환성을 다시 확인하세요. DB 연결 오류는 POSTGRES_HOST, 포트, DB 소유자와 인증 설정을 확인합니다.

## 자동 테스트

> **테스트가 DB 행을 삭제합니다.** 별도 PostgreSQL 인스턴스의 빈 전용 DB를 준비하세요. 운영 설정이나 업무 파일 볼륨을 재사용하지 마세요. 이름의 _test 접미사만으로 안전이 보장되지 않습니다.

위 백엔드 환경에서 전용 DB와 전용 임시 파일 경로로 바꾼 뒤 실행합니다. 첫 명령은 기본 모드의 API 차단을, 두 번째는 기존 라우터까지 켠 회귀 동작을 확인합니다.

~~~bash
export POSTGRES_DB=itnb_test FILES_DIR="$(mktemp -d)"
unset NAS_MARKER
python -m pip install 'pytest>=8,<10' 'httpx>=0.27,<1'
alembic upgrade head
ENABLE_LEGACY=0 python -m pytest -q tests/test_validator.py
ENABLE_LEGACY=1 python -m pytest -q tests
~~~

Compose 기반 `bash scripts/test.sh`는 무작위 프로젝트 이름, 임시 DB 및 파일 경로를 사용합니다. 별도 운영 설정 파일을 읽지 않습니다. Docker 빌드의 pip 통신이 차단되면 위 직접 실행 또는 승인된 사내 패키지 저장소를 사용합니다.

## 코드 탐색

| 위치 | 책임 |
|---|---|
| backend/app/main.py | legacy 모듈 노출 정책과 공통 보안 응답 |
| backend/app/admin.py | 직급 및 계정 변경, 세션 만료 |
| backend/app/inspect_docs.py | 원문 위치, 표 추출, 필수값·날짜·십진 계산·교차 비교 |
| backend/app/validator.py | 프로젝트 권한, 규칙 이력, 결과·파일·검토 API |
| backend/app/templates_api.py | 양식 등록, 분석, 확정 필드 및 복원 |
| frontend/components/Workspace.tsx | 검증·대시보드·보관함·프로젝트·규칙 화면 |
| backend/tests/test_validator.py | 권한, 수치 오류, 병합 셀, 근거, 재검증과 NAS 표식 시험 |

검증 결과는 validation_runs에 저장합니다. 파일은 Customers/고객ID/프로젝트ID/유형/실행별UUID 아래에 보관합니다. 0번은 대상, 그 뒤는 업로드한 기준 파일입니다. 기존 이력을 기준으로 사용하면 원본 경로를 참조합니다. 검토 의견은 DB에 별도로 기록합니다. 동일 해시는 경고하며 원본을 덮어쓰지 않습니다.

## 검증 경계와 후속 평가

- 텍스트가 없는 문서와 표를 읽지 못한 경우 확인 불가입니다. 서명·직인 진위, 계약 조항 의미, 통화 환산, 변경계약 자동 우선순위, 마진 분석은 수행하지 않습니다.
- 필수항목 지정은 규칙 버전으로 보존합니다. 단일 위치 매핑은 표 머리글 기반 품목 행 분석과 별개입니다. 총액 계산은 정수 원 단위, 수량은 양의 정수 기준입니다. 단위 변환과 소수 수량은 별도 기준이 필요합니다.
- 기준 문서가 여러 개면 각각과 비교합니다. 값이 충돌하면 최신 계약을 담당자가 지정해야 합니다. 같은 모델을 묶어 수량을 비교하므로 별도 옵션·라인을 구분해야 하는 문서는 반드시 검토하세요.
- 일반 등급 업로드 감지와 회사명 비교는 추출된 값에 의존합니다. 누락된 값은 알아낼 수 없습니다. 이름만으로 소유권을 증명하지 않습니다. 파일 형식 검사 외에 운영용 악성 파일 격리, VDI 정책 및 다운로드 감사를 병행하세요.
- 대시보드 횟수는 한국 시간 기준입니다. 상태별 수는 재검증 체인 최신본만 계산합니다. 이력 목록과 통계는 현재 소규모 파일럿 기준으로 전체 권한 범위를 읽습니다. 대량 도입 전 페이지 분할·집계 부하 및 파서 리소스 한도를 시험하세요.
- 신규 모드에서는 기존 전사 조회 경로가 비활성입니다. ENABLE_LEGACY=1은 격리된 회귀 환경에만 적용하세요. scripts/release.sh는 변경 사항만 보여주며 푸시하지 않습니다.

## 인증서 검사 네트워크의 컨테이너 빌드

사내 TLS 검사 환경에서 pip 또는 npm이 인증서 체인을 검증하지 못하면 인프라 담당자가 승인한 **공개 CA 인증서 묶음**을 준비합니다. 개인키나 서버용 비밀키는 사용하지 않습니다. Docker BuildKit으로 빌드 시에만 전달합니다. 인증서 검증을 해제하지 마세요.

~~~bash
export BUILD_CA=/etc/ssl/certs/ca-certificates.crt
docker compose -f docker-compose.yml -f docker-compose.ca.yml build backend frontend
~~~

운영은 기존 COMPOSE_FILE 목록 뒤에 :docker-compose.ca.yml 을 추가합니다. 테스트 스크립트는 Linux의 위 경로를 기본으로 사용하고 BUILD_CA로 변경할 수 있습니다. 테스트 컨테이너에서는 pytest 설치에도 이 파일을 읽습니다. 호스트의 DNS·저장소 접속 정책을 확인하세요. 이미지 레이어 생성 중 공간 부족이 발생하면 docker info, docker system df, df -h로 실제 Docker 저장 경로와 여유 용량을 우선 확인하세요. 운영 데이터 볼륨을 임의 삭제하지 마세요.
