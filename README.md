# ITNB Executive AI
### Document Validator　·　업무 문서 검증

[![Python](https://img.shields.io/badge/Python-3.12-24588C)](backend/app/inspect_docs.py)
[![Next](https://img.shields.io/badge/Next.js-16-162333)](frontend/components/Workspace.tsx)
[![Postgres](https://img.shields.io/badge/PostgreSQL-17-386590)](backend/alembic/versions)
[![Mode](https://img.shields.io/badge/AI_API-OFF-087C68)](backend/app/main.py)

**직원이 작성한 원본을 보존하며 제출 전에 품목, 수량, 금액, 누락과 문서 간 차이를 확인합니다.**
사내에서 규칙을 실행합니다. AWS 계정이나 생성형 AI 키가 필요하지 않습니다.

[시작하기](#시작하기) · [검증 예제](#검증-예제) · [운영 VM과 NAS](docs/OPERATIONS.md) · [코드 및 테스트](docs/DEVELOPMENT.md)

> **도입 단계**　사내 시험 운영 후보입니다. 실제 업무 양식별 정답 대조, 접근 정책 승인, VDI·NAS 연결 및 복구 훈련 후 운영을 시작하세요. 검증 확인은 계약·발주·납품·검수 승인 또는 문서 발송을 수행하지 않습니다.

## 한눈에 보기

~~~mermaid
flowchart LR
    A[사내 VDI] -->|HTTPS| B[Nginx]
    B --> C[Next.js]
    B --> D[FastAPI]
    D --> E[문서 추출과 규칙 검증]
    D --> F[(PostgreSQL)]
    D --> G[원본과 검증 결과]
    G --> H[VM 볼륨 또는 NAS]
~~~

| 메뉴 | 하는 일 |
|---|---|
| **[사업 관리](docs/WORKSPACE.md)** | 매입 단가 비교, 손익·월별·분기별 실적, 분할 납품, 자산·계약과 제조사 기준을 관리합니다. |
| **문서 자동 작성** | 사내에 별도로 설치한 두 양식으로 초안을 작성합니다. [설치와 입력](docs/WORKSPACE.md) |
| **대시보드** | 접근 가능한 프로젝트와 고객사, 오늘·월간 검증 횟수, 7일 그래프와 문서 분포, 최신 상태, 오류 유형과 관리자용 만료 예고를 확인합니다. |
| **문서 검증** | 첫 파일을 대상으로 지정하고 나머지 파일 또는 기존 이력을 기준으로 대조합니다. |
| **검증 기준 관리** | 프로젝트·유형별 필수 항목, 단일 값 위치, VAT, 절사·반올림, 분할 및 단가 비교 규칙을 버전별로 보관합니다. |
| **거래처·프로젝트 관리** | 기존 프로젝트 연결, 고객사·공급사 등록, 계약·발주번호, 일정 메모 및 참여자 권한을 설정합니다. |
| **문서 보관함** | 파일명·유형·고객·상태를 검색하고 원본 위치, 이전·수정 결과, 확인 의견과 Excel 보고서를 봅니다. |
| **관리자 설정** | 사용자와 직급·부서·역할을 지정하고 감사 기록을 확인합니다. |

## 시작하기

**기존 설치라면 먼저 [운영 전환 절차](docs/OPERATIONS.md)를 읽으세요.** 아래 명령은 새 개발 환경용입니다. Linux 또는 WSL에서 Git과 Docker Compose v2를 사용합니다. Docker를 사용할 수 없으면 [Python·Node 직접 실행](docs/DEVELOPMENT.md)을 따르세요.

~~~bash
git clone --branch develop/document-validator --single-branch https://github.com/sunwoopark1213-rgb/ITNB_AI.git
cd ITNB_AI
umask 077
cfg="$HOME/.config/itnb-ai"
mkdir -p "$cfg"
# 새 설치에서만 실행합니다. 기존 설정은 덮어쓰지 않습니다.
if [ ! -e "$cfg/app.env" ]; then
  printf 'POSTGRES_DB=itnb\nPOSTGRES_USER=itnb\nPOSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)" > "$cfg/app.env"
fi
if [ ! -e "$cfg/.env" ]; then
  printf 'ENABLE_LEGACY=0\nSLACK_ENABLED=false\nAI_PROVIDER=mock\n' > "$cfg/.env"
fi
docker compose config --quiet
docker compose build backend frontend
docker compose up -d db
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend alembic current
docker compose up -d backend frontend
docker compose exec backend python -m app.create_user
~~~

최초 계정의 역할은 **admin**입니다. 초기화가 끝나면 [개발 화면](http://127.0.0.1:3000)에서 로그인하고 [DB 상태](http://127.0.0.1:8000/api/health)를 확인하세요. 개발 포트는 루프백에서만 사용합니다. 마이그레이션 목표는 **0024**입니다.

1. 관리자 설정에서 담당자와 검토자 계정을 각각 만듭니다. 대표이사는 관리자 계정으로 지정하며 임원 역할을 함께 사용합니다.
2. 거래처·프로젝트 관리에서 신규 프로젝트를 만들거나 기존 프로젝트를 연결합니다. 참여자 체크, 가격 등급, 역할과 다운로드 허용을 지정하고 저장합니다.
3. 검증 기준 관리에서 프로젝트와 문서 종류를 선택합니다. 필요하면 원본 양식 등록으로 들어가 그룹과 버전을 관리합니다. 등록한 양식의 추천 좌표는 검증 기준에 직접 확인해 반영해야 합니다.
4. 문서 검증에서 대상을 먼저 선택하세요. 각 파일은 10 MiB 이하, 한 번에 6개까지입니다. 보관함에서 같은 프로젝트의 기준 1개를 추가할 수도 있습니다.
5. 결과의 원본 위치를 확인한 뒤 기존 업무 프로그램에서 수정하세요. **재검증**을 선택하고 기준 자료도 다시 지정합니다. 최신 결과에서 다른 검토자가 사유를 남겨 확인합니다.

## 검증 예제

[정상 발주 예제](docs/examples/order.csv)와 [수정이 필요한 예제](docs/examples/order-error.csv)는 모두 가상 자료입니다. 발주서와 매입 등급을 선택하고 오류 예제를 대상으로, 정상 예제를 기준으로 넣어 보세요.

| 항목 | 입력 | 기대 | 판정 |
|---|---:|---:|---|
| 수량 × 단가 | 2 × 100 | 200 | 정상 |
| 품목 부가세 | 25 | 20 | 오류 |
| 합계 부가세 | 25 | 20 | 오류 |
| 총금액 | 225 | 220 | 오류 |

| 화면 상태 | 다음 행동 |
|---|---|
| 🟢 정상 | 해당 규칙을 충족했습니다. 전체 문서의 적법성을 뜻하지 않습니다. |
| 🟡 주의 | 동적 날짜, 부분 납품, 중복 원본 등 예외를 확인하고 검토 의견을 남깁니다. |
| 🔴 오류 | 입력값을 수정하고 재검증합니다. |
| ⚪ 확인 불가 | 누락된 기준·위치·판독 문제를 확인합니다. 오류와 함께 최종 확인을 차단합니다. |

## 지원 범위

- 견적서, 발주서, 납품확인서, 검수요청서, 검수확인서를 선택할 수 있습니다. 현재 공통 규칙과 프로젝트별 설정을 사용합니다.
- XLSX·XLS는 표 머리글, DOCX는 표와 문단, CSV는 열, TXT·텍스트 PDF는 주로 ‘항목명: 값’ 형태를 읽습니다. Word의 표1!B2는 첫 표 2행 2열입니다. PDF 좌표는 페이지와 추출 줄이며 원본의 물리 좌표가 아닙니다.
- XLSX 수식은 실행하지 않습니다. 동적 날짜는 주의, 그 밖의 수식은 확인 불가가 될 수 있습니다. HWP·HWPX, 스캔 OCR, 암호 문서, 임의 복잡 표의 자동 해석은 지원하지 않습니다.
- 기본 과세 10%, 원 단위 절사입니다. 세율 0% 또는 10%와 반올림을 설정할 수 있습니다. 매입·판매 의미가 같은 경우에만 단가 비교를 켜세요. 누계는 동일 프로젝트·발주번호·가격 범위의 확인된 최신 문서 기준 참고값입니다.
- 매입·판매·혼합 등급은 업로더가 지정합니다. 자동 가격 감지는 보조 수단이며 가격이 포함된 문서는 일반 등급에 넣지 마세요. 실거래 원본·개인정보·키·백업은 Git에 저장하지 않습니다.
- 메일·챗봇·Slack·정산·자동생성 등 기존 모듈은 소스에 보존했습니다. 기본 API에서 제외하고 스케줄러를 별도 프로필로 분리했습니다. 운영에서 ENABLE_LEGACY를 켜지 마세요.

## 운영 자료

| 문서 | 용도 |
|---|---|
| [운영자 안내](docs/OPERATIONS.md) | VM, TLS, NAS, 백업, 복구, 권한, 인수 시험 |
| [개발자 안내](docs/DEVELOPMENT.md) | Docker 없는 실행, 자동 테스트, 판정 로직, 알려진 제한 |
| [직접 적용할 변경 내용](https://github.com/sunwoopark1213-rgb/ITNB_AI/compare/main...develop/document-validator) | main과 개발 브랜치 비교 |
