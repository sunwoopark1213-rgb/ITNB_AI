# 운영 전환 · Citrix VM과 Synology

[개요](../README.md) / [개발 환경](DEVELOPMENT.md)

## 1　기존 설치 보호

- Git의 main과 운영 DB는 별개입니다. 현재 실행 이미지 ID, 배포 커밋, Compose 프로젝트 이름, 실제 볼륨 이름, 환경 파일과 인증서를 안전한 곳에 기록합니다. 다른 프로젝트 이름으로 실행하면 새 빈 볼륨이 보일 수 있습니다.
- 쓰기를 중단하고 기존 버전의 PostgreSQL 사용자 DB를 pg_dump -Fc로 백업합니다. /data/files 전체와 환경 설정도 같은 시점에 별도 보관합니다. 이전 DB에는 validation_runs가 없으므로 아래 0024용 검증기는 마이그레이션 후 사용합니다.
- 격리된 VM에 백업을 복원하고 기존 계정 로그인·파일 열람을 확인합니다. 리허설 없이 운영 볼륨에 마이그레이션을 실행하지 마세요. 0023은 직급, 0024는 부서·프로젝트 검증 설정·검증 이력을 추가합니다. 기존 0001~0022는 유지합니다.
- 검증 전용 모드에서 기존 발주·일정·첨부 화면과 API는 운영 흐름에 연결되지 않습니다. 과거 파일이 신규 검증 보관함으로 자동 변환되지 않습니다. 필요한 파일은 기존 시스템에서 승인된 방식으로 내보낸 뒤 등록하세요.

## 2　VM 및 네트워크

Ubuntu 24.04 LTS, 4 vCPU, RAM 8~16 GB, VM 디스크 100~200 GB는 시험 출발점입니다. 실제 Citrix Hypervisor 버전과 Linux 게스트 지원, SR 여유량, 예약 메모리, 백업 및 동시 검증 부하를 확인하세요. PostgreSQL 볼륨은 VM 내부에 둡니다.

1. 사내 DNS에 내부 FQDN을 등록하고 해당 이름의 TLS 인증서를 준비합니다. VDI에서 발급 CA를 신뢰하도록 구성합니다.
2. 방화벽은 VDI 대역에서 VM의 TCP 443과 필요 시 리디렉션용 80만 허용합니다. SSH는 관리망으로 제한합니다. 컨테이너의 3000, 8000, 5432는 외부 공개하지 않습니다. Docker의 포트 게시와 호스트 방화벽 정책이 실제 일치하는지 확인하세요.
3. [Docker Engine 및 Compose 설치](https://docs.docker.com/engine/install/ubuntu/) 후 README의 Git 복제와 설정 파일 준비만 수행합니다. app.env와 .env는 전용 운영 계정 소유, 모드 600으로 관리합니다. 기존 DB 비밀번호를 임의로 교체하지 않습니다.
4. ~/.config/itnb-ai/certs/fullchain.pem 및 privkey.pem을 준비합니다. 개인키 접근을 제한합니다. ENABLE_LEGACY=0, SLACK_ENABLED=false, AI_PROVIDER=mock을 확인하고 과거 웹훅과 메일 키를 제거합니다.

## 3　NAS 선택 적용

전용 서비스 계정과 최소 접근 권한으로 SMB3 또는 NFS 공유를 VM에 마운트합니다. 계정 파일은 Git과 Compose 외부에 두고 관리자 계정은 사용하지 않습니다. DSM 버전과 ACL은 [Synology 공식 도움말](https://kb.synology.com/ko-kr/DSM)에서 확인하세요. 아래 경로는 예시입니다.

~~~bash
export NAS_PATH=/mnt/itnb-documents
mountpoint -q "$NAS_PATH" || exit 1
findmnt -T "$NAS_PATH"
~~~

기대하는 원격 공유인지 확인한 후 NAS 관리자가 공유 루트에 .itnb-id 파일을 만듭니다. 내용은 이 공유를 식별하는 고유 문자열 한 줄입니다. VM의 로컬 마운트 지점에는 같은 표식을 만들지 않습니다. 서비스 계정은 표식 읽기, 업무 하위 디렉터리 읽기·쓰기 권한이 필요합니다. 기존 볼륨을 전환할 때는 **쓰기를 중단한 상태에서 원본 전체를 먼저 복사하고 파일 수와 SHA-256을 비교**하세요. 빈 NAS를 기존 볼륨 위에 연결하면 이전 파일이 가려집니다.

~~~bash
# 레포지토리 루트의 운영 셸에서 매번 같은 구성으로 실행
export NAS_MARKER='현장에서-정한-공유-식별값'
export COMPOSE_FILE=docker-compose.prod.yml:docker-compose.nas.yml
test "$(cat "$NAS_PATH/.itnb-id")" = "$NAS_MARKER" || exit 1
~~~

NAS를 사용하지 않으면 위 블록 대신 아래 한 줄만 사용합니다.

~~~bash
export COMPOSE_FILE=docker-compose.prod.yml
~~~

NAS 환경변수는 호스트의 Compose 치환용입니다. 컨테이너용 env_file만으로 설정되지 않습니다. 재부팅 시 공유 마운트 후 Compose를 시작하도록 서비스 의존성을 설정하세요. 네트워크 파일시스템 장애로 I/O가 멈추면 OS 타임아웃까지 요청이 지연될 수 있습니다.

## 4　서비스 시작

~~~bash
docker compose config --quiet
docker compose build backend frontend
docker compose up -d db
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend alembic current
docker compose up -d backend frontend nginx
docker compose ps
docker compose exec backend python -c 'from app.validator import root; print(root())'
# 새 설치에서만 관리자 생성
docker compose exec backend python -m app.create_user
~~~

운영 쿠키는 Secure입니다. HTTPS로 /api/health의 database=connected를 확인하고 관리자 로그인 후 저장소 상태를 확인합니다. 이 상태는 쓰기와 복구 성공을 보장하지 않으므로 예제 업로드와 다운로드까지 확인하세요. Nginx의 프록시 헤더 신뢰는 내부 컨테이너 네트워크가 격리된 경우에만 사용하세요.

## 5　권한과 양식

| 계정 | 기본 범위 |
|---|---|
| admin | 계정·프로젝트·규칙·양식·로그 및 전체 자료 접근. 신뢰된 최소 인원으로 제한 |
| executive + 대표이사 | 전사 자료와 계정 관리. 관리자·대표이사 계정 수정 및 신규 지정은 금지 |
| 일반 executive, staff | 배정 프로젝트만 접근. 부서·직급은 표시 정보이며 자동으로 가격 권한이 열리지 않음 |
| 프로젝트 담당자 | 지정 범위 업로드·결과 열람. 최종 확인 불가 |
| 검토자·부서 책임자·임원 | 배정 범위에서 타인이 작성한 최신 결과 확인 가능 |

일반은 가격 없는 자료만, 매입·판매는 일반 및 해당 영역만, 매입·판매 혼합은 모든 가격 범위를 포함합니다. 다운로드는 별도 설정합니다. 화면상 값은 복사될 수 있습니다. 부서별 일괄 상속이나 DRM은 제공하지 않습니다. 프로젝트 메모·규칙 설명에 민감 가격을 쓰지 마세요. 계정 변경 시 기존 세션이 폐기됩니다. 관리자 권한을 자동 배정하지 않습니다.

양식은 검증 기준 관리 → 원본 양식 등록에서 회사명별 그룹을 만들어 등록합니다. ITNB_로 시작하는 Excel 발주서와 외부 회사명으로 시작하는 Word 발주서를 각 그룹에 한 개씩 등록하세요. 실제 문서는 공개 레포지토리에 포함되지 않습니다. 아래는 관리자용 선택적 일괄 등록입니다. 전용 폴더에 두 양식만 두세요. 임시 컨테이너에서 테스트 클라이언트 의존성을 설치하므로 망 정책상 불가하면 화면에서 등록하세요.

~~~bash
export ORDER_OWNER='외부회사명'
docker compose run --rm -e ORDER_OWNER -v /srv/private-orders:/orders:ro backend sh -c 'pip install "httpx>=0.27,<1" && python -m app.import_orders /orders'
~~~

자동 등록은 이름과 확장자 기준이며 양식 진위 확인은 담당자가 수행합니다. 해당 그룹에 발주서가 있으면 건너뜁니다. 관리자와 대표이사만 원본 양식을 관리할 수 있습니다. 계정과 양식 작업 이력은 관리자 설정에서 확인합니다.

## 6　백업과 복원

업무 쓰기를 멈추고 실제 배포 때의 COMPOSE_FILE 및 NAS 관련 변수를 유지합니다. 백업 디렉터리는 서비스 데이터 볼륨과 다른 장애 영역에 지정하세요. Python 3, tar, sha256sum과 충분한 임시 공간 및 PostgreSQL 임시 DB 생성 권한이 필요합니다.

~~~bash
export BACKUP_ROOT=/srv/secure-backups
bash scripts/backup.sh
~~~

pg_dump와 tar를 생성하고 체크섬을 기록합니다. 검증기는 같은 PostgreSQL 서비스의 고유한 임시 DB에 복원하고 임시 디렉터리에 파일을 풀어 신규 검증 및 원본 양식의 SHA-256을 비교합니다. 임시 DB와 디렉터리는 종료 시 삭제됩니다. 검증용 DB 생성이 운영 정책에 맞지 않으면 격리 PostgreSQL로 복제한 뒤 아래 검증기만 별도 실행하세요. 검증기는 신뢰할 수 있는 백업에만 사용합니다.

~~~bash
bash scripts/verify-backup.sh /srv/secure-backups/백업폴더
~~~

복구 시에는 신규 격리 VM과 빈 DB에서 시작합니다. 운영 네트워크 통신을 차단하고 새 파일 볼륨에 files.tar를 풉니다. NAS 표식은 올바른 공유인지 재확인하세요. 초기화된 **빈** DB에만 다음 명령을 실행합니다.

~~~bash
docker compose exec -T db sh -c 'pg_restore --exit-on-error --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < /경로/db.dump
~~~

일치하는 코드 버전에서 원본·결과·확인 이력을 대조하고 복구 시간과 데이터 손실 구간을 기록합니다. 백업을 암호화하고 접근 권한·보존 주기·오프사이트 사본을 별도로 관리하세요.

## 7　전환 승인과 원복

- VDI에서 담당자, 검토자, 미배정 직원으로 검색·직접 URL·다운로드·가격 등급을 시험합니다. 미배정 자료 노출은 0건이어야 합니다.
- 정상·고의 오류·부분 납품·수정본의 실제 정답표를 마련합니다. 문서별 오탐·미탐과 확인 불가를 기록하고 회사가 승인한 기준을 통과해야 합니다.
- 시험 VM에서 NAS 표식을 불일치시켜 저장 중단과 로컬 대체 파일 부재를 확인합니다. 복구 후 재검증합니다.
- 문제 발생 시 신규 쓰기를 멈추고 전환 이후의 DB와 파일을 별도 보존합니다. 이전 이미지·구성·파일 경로를 복귀합니다. 신규 열과 테이블은 유지하고 이전 버전과의 호환성을 사전 검증합니다. 이전 시점 백업 복구가 필요하면 전환 이후 자료의 재반영 계획을 승인받습니다. 자동 downgrade, 볼륨 삭제, 운영 DB 초기화를 하지 않습니다.
