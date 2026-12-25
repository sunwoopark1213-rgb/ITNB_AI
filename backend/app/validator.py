import hashlib
import io
import json
import os
import re
import shutil
import uuid
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from openpyxl import Workbook
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import files
from app.admin import account_manager
from app.auth import audit, get_current_user, get_db
from app.inspect_docs import ALIASES, extract, inspect, norm, number, val
from app.models import KST, Customer, Project, Supplier, User
from app.models import ValidationRun as Run
from app.models import ValidationSettings as Settings
from app.template_analysis import MAX_SIZE

router = APIRouter(prefix="/api/validator")
DB = Depends(get_db)
USER = Depends(get_current_user)
MANAGER = Depends(account_manager)
TYPES = ["견적서", "발주서", "납품확인서", "검수요청서", "검수확인서"]
Scope = Literal["일반", "매입", "판매", "매입·판매"]


class Grant(BaseModel):
    role: Literal["담당자", "검토자", "부서 책임자", "임원"] = "담당자"
    price: Scope = "일반"
    download: bool = False


class ProjectIn(BaseModel):
    customer: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=200)
    supplier: str = Field(default="", max_length=200)
    contract: str = Field(default="", max_length=100)
    order: str = Field(default="", max_length=100)
    memo: str = Field(default="", max_length=1500)
    members: dict[int, Grant] = {}
    version: int = 0


class Rule(BaseModel):
    kind: str
    required: list[str] = Field(max_length=30)
    mapping: dict[str, str] = {}
    rate: Literal[0, 10] = 10
    rounding: Literal["절사", "반올림"] = "절사"
    partial: bool = True
    price: bool = False
    note: str = Field(default="", max_length=500)


def root():
    p = files.FILES_DIR
    marker = os.getenv("NAS_MARKER")
    if marker and (
        not (p / ".itnb-id").is_file() or (p / ".itnb-id").read_text().strip() != marker
    ):
        raise HTTPException(503, "NAS 식별값을 확인하세요. 저장소 접근 중단")
    return p


def manager(u):
    return u.role == "admin" or (u.role == "executive" and u.position == "대표이사")


def rights(s, u):
    if manager(u):
        return Grant(role="임원", price="매입·판매", download=True)
    m = s.config["members"].get(str(u.id))
    return Grant(**m) if m else None


def allow(g, scope):
    return g and (scope == "일반" or scope == g.price or g.price == "매입·판매")


def access(db, pid, u, lock=False):
    s = db.get(Settings, pid, with_for_update=lock)
    if not s or not rights(s, u):
        raise HTTPException(403, "프로젝트 권한이 없습니다.")
    return s, rights(s, u)


def log(db, u, request, action, id):
    audit(
        db,
        action,
        request,
        user_id=u.id,
        email=u.email,
        target_type="validation",
        target_id=id,
    )
    db.commit()


@router.get("/workspace")
def workspace(db: Session = DB, u: User = USER):
    projects = []
    expiries = []
    today = datetime.now(KST).date()
    for s in db.scalars(select(Settings)):
        if manager(u):
            for item in s.config.get("ledger", []):
                if (
                    item["category"] in ("라이선스", "장비", "유지보수", "단종")
                    and item["end"]
                ):
                    days = (date.fromisoformat(item["end"]) - today).days
                    if 0 <= days <= 90:
                        expiries.append(
                            {
                                "project": s.config["name"],
                                "category": item["category"],
                                "model": item["model"],
                                "days": days,
                            }
                        )
        g = rights(s, u)
        if g:
            projects.append(
                dict(
                    id=s.project_id,
                    **{
                        k: v
                        for k, v in s.config.items()
                        if not k.startswith("ledger") and (k != "members" or manager(u))
                    },
                    grant=g,
                )
            )
    out = dict(projects=projects, types=TYPES, keys=list(ALIASES), manage=manager(u))
    if manager(u):
        out["expiries"] = sorted(expiries, key=lambda x: x["days"])
        out["users"] = [
            dict(id=x.id, name=x.name, department=x.department)
            for x in db.scalars(select(User).where(User.is_active))
        ]
        out["existing"] = [
            dict(id=p.id, name=p.name, customer=c.name)
            for p, c in db.execute(
                select(Project, Customer)
                .join(Customer, Customer.id == Project.customer_id)
                .where(Project.is_active, Customer.is_active)
            )
            if not db.get(Settings, p.id)
        ]
        try:
            out["storage"] = (
                "연결됨"
                if root().is_dir() and os.access(root(), os.W_OK)
                else "쓰기 경로 확인"
            )
        except (OSError, HTTPException):
            out["storage"] = "저장소 장애"
    return out


@router.put("/projects/{pid}")
def configure(
    pid: int, data: ProjectIn, request: Request, db: Session = DB, u: User = MANAGER
):
    config = data.model_dump(mode="json")
    for k in ("customer", "name", "supplier"):
        config[k] = config[k].strip()
    if not config["customer"] or not config["name"]:
        raise HTTPException(422, "이름을 입력하세요.")

    def entity(cls, name):
        matches = db.scalars(select(cls).where(cls.name == name, cls.is_active)).all()
        if len(matches) > 1:
            raise HTTPException(409, "동명 거래처를 확인하세요.")
        if matches:
            return matches[0]
        row = cls(name=name)
        db.add(row)
        db.flush()
        return row

    if pid == 0:
        c = entity(Customer, config["customer"])
        if db.scalar(
            select(Project.id).where(
                Project.name == config["name"], Project.customer_id == c.id
            )
        ):
            raise HTTPException(409, "기존 프로젝트를 선택하세요.")
        p = Project(
            customer_id=c.id, name=config["name"], status="active", created_by=u.id
        )
        db.add(p)
        db.flush()
        pid = p.id
    else:
        p = db.get(Project, pid, with_for_update=True)
        if (
            not p
            or not p.customer_id
            or db.get(Customer, p.customer_id).name != config["customer"]
            or p.name != config["name"]
        ):
            raise HTTPException(409, "프로젝트 이름과 고객사를 확인하세요.")
    s = db.get(Settings, pid, with_for_update=True)
    if not s:
        s = Settings(project_id=pid, config={})
        db.add(s)
    if data.version != s.config.get("version", 0):
        raise HTTPException(409, "새로고침 후 다시 시도하세요.")
    if config["supplier"]:
        entity(Supplier, config["supplier"])
    for uid in data.members:
        if not db.get(User, uid):
            raise HTTPException(422, "사용자를 확인하세요.")
    s.config = dict(
        {k: v for k, v in s.config.items() if k.startswith("ledger")},
        **config,
        rules=s.config.get("rules", []),
    )
    s.config["version"] += 1
    log(db, u, request, "project_access", pid)
    return {"id": pid}


@router.post("/rules/{pid}")
def rule(pid: int, data: Rule, request: Request, db: Session = DB, u: User = MANAGER):
    s, _ = access(db, pid, u, True)
    if len(set(data.mapping.values())) != len(data.mapping):
        raise HTTPException(422, "위치 중복을 확인하세요.")
    if (
        data.kind not in TYPES
        or (set(data.mapping) | set(data.required)) - ALIASES.keys()
    ):
        raise HTTPException(422, "필드 또는 유형을 확인하세요.")
    if any(
        not re.fullmatch(r".{1,80}![A-Z]{1,3}[1-9][0-9]{0,3}", loc)
        for loc in data.mapping.values()
    ):
        raise HTTPException(422, "위치는 발주서!C6 또는 표1!B4 형식으로 입력하세요.")
    rules = s.config["rules"]
    s.config = {
        **s.config,
        "version": s.config["version"] + 1,
        "rules": rules
        + [
            dict(
                **data.model_dump(),
                version=len(rules) + 1,
                by=u.name,
                date=datetime.now(KST).isoformat(),
            )
        ],
    }
    log(db, u, request, "rule_version", pid)
    return {"version": len(rules) + 1}


def summary(r):
    p = r.payload
    return dict(
        id=r.id,
        project=r.project_id,
        previous=r.previous,
        created=r.created,
        author=r.author,
        kind=p["kind"],
        scope=p["scope"],
        name=p["docs"][0]["name"],
        counts=dict(Counter(x["status"] for x in p["checks"])),
        errors=[x["key"] for x in p["checks"] if x["status"] == "오류"],
        review=r.review,
    )


@router.get("/runs")
def runs(db: Session = DB, u: User = USER):
    grants = {s.project_id: rights(s, u) for s in db.scalars(select(Settings))}
    return [
        summary(r)
        for r in db.scalars(
            select(Run)
            .where(Run.project_id.in_([k for k, g in grants.items() if g]))
            .order_by(Run.id.desc())
        )
        if allow(grants[r.project_id], r.payload["scope"])
    ]


def visible(db, u, rid, lock=False):
    r = db.get(Run, rid, with_for_update=lock)
    if not r:
        raise HTTPException(404, "이력이 없습니다.")
    _, g = access(db, r.project_id, u)
    if not allow(g, r.payload["scope"]):
        raise HTTPException(403, "금액 열람 권한이 없습니다.")
    return r, g


def stored(meta):
    try:
        path = root() / meta["path"]
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != meta["hash"]:
            raise HTTPException(409, "파일 무결성 확인 실패")
        return data
    except OSError:
        raise HTTPException(503, "보관 파일을 확인하세요.")


@router.post("/preview")
def preview(
    pid: int = Form(),
    kind: str = Form(),
    scope: Scope = Form(),
    upload: UploadFile | None = None,
    db: Session = DB,
    u: User = USER,
):
    s, g = access(db, pid, u)
    if not allow(g, scope):
        raise HTTPException(403, "가격 권한을 확인하세요.")
    if kind not in TYPES or not upload:
        raise HTTPException(422, "문서 유형과 파일을 확인하세요.")
    data = upload.file.read(MAX_SIZE + 1)
    if not data or len(data) > MAX_SIZE:
        raise HTTPException(422, "빈 파일이거나 10 MiB를 초과했습니다.")
    mapping = next(
        (r["mapping"] for r in reversed(s.config["rules"]) if r["kind"] == kind), {}
    )
    try:
        return extract(upload.filename or "", data, mapping)
    except Exception:
        raise HTTPException(422, "파일 형식, 암호 또는 표 구조를 확인하세요.")


def correct(doc, raw):
    try:
        edits = json.loads(raw)
        if not isinstance(edits, dict) or len(edits) > 500:
            raise ValueError
        known = {
            c["at"]: c for line in [doc["fields"], *doc["items"]] for c in line.values()
        }
        for at, value in edits.items():
            if (
                at not in known
                or not isinstance(value, str)
                or not value.strip()
                or len(value) > 200
            ):
                raise ValueError
            c = known[at]
            c["original"] = c["value"]
            c["value"] = value.strip()
    except (ValueError, TypeError):
        raise HTTPException(422, "보정 위치와 값(1~200자)을 확인하세요.")


@router.post("/runs")
def run(
    request: Request,
    pid: int = Form(),
    kind: str = Form(),
    scope: Scope = Form(),
    uploads: list[UploadFile] = None,
    corrections: str = Form("{}"),
    previous: int = Form(0),
    reference: int = Form(0),
    db: Session = DB,
    u: User = USER,
):
    s, g = access(db, pid, u, True)
    cfg = s.config
    if kind not in TYPES or not uploads or len(uploads) > 6:
        raise HTTPException(422, "대상 파일 1개, 기준 파일 최대 5개")
    if not allow(g, scope):
        raise HTTPException(403, "금액 열람 권한을 확인하세요.")
    if previous:
        old, _ = visible(db, u, previous)
        if (
            old.project_id != pid
            or old.payload["kind"] != kind
            or old.payload["scope"] != scope
            or db.scalar(select(Run.id).where(Run.previous == previous))
        ):
            raise HTTPException(
                409, "동일 프로젝트·유형·보안 등급의 최신 이력만 재검증 가능합니다."
            )
    policy = next(
        (x for x in reversed(cfg["rules"]) if x["kind"] == kind),
        dict(
            **Rule(
                kind=kind,
                required=["품명", "수량"]
                + (["단가", "합계"] if kind in TYPES[:2] else []),
            ).model_dump(),
            version=0,
        ),
    )
    docs = []
    blobs = []
    for index, file in enumerate(uploads):
        data = file.file.read(MAX_SIZE + 1)
        if len(data) > MAX_SIZE:
            raise HTTPException(413, "개별 파일은 10 MiB 이하입니다.")
        name = Path((file.filename or "").replace(chr(92), "/")).name[:200]
        try:
            doc = extract(name, data, policy["mapping"] if not index else None)
        except Exception:
            raise HTTPException(422, "파일 형식·암호·크기 또는 문서 구조를 확인하세요.")
        doc["hash"] = hashlib.sha256(data).hexdigest()
        if not index:
            correct(doc, corrections)
        docs.append(doc)
        blobs.append(data)
    if reference:
        ref, _ = visible(db, u, reference)
        if ref.project_id != pid or not allow(Grant(price=scope), ref.payload["scope"]):
            raise HTTPException(409, "다른 프로젝트 또는 상위 가격 등급입니다.")
        doc = ref.payload["docs"][0]
        stored(doc)
        docs.append(doc)
    if len(set(d["hash"] for d in docs)) != len(docs):
        raise HTTPException(409, "같은 파일을 중복 선택했습니다.")
    if any(
        val(d["fields"], "고객사")
        and norm(val(d["fields"], "고객사")) != norm(cfg["customer"])
        for d in docs[1:]
    ):
        raise HTTPException(409, "기준 문서 고객사가 다릅니다.")
    context = {
        "고객사": cfg["customer"],
        "프로젝트": cfg["name"],
        "발주번호": cfg["order"],
        "계약번호": cfg["contract"],
        "공급사": cfg["supplier"],
    }
    checks = inspect(docs[0], docs[1:], policy, context)
    for line in [docs[0]["fields"], *docs[0]["items"]]:
        for k, c in line.items():
            if "original" in c:
                checks.append(
                    dict(
                        status="주의",
                        key=k + " 수동 보정",
                        hint="원본과 보정값을 대조하세요",
                        source="사용자 입력",
                        actual=c["value"],
                        expected=c["original"],
                        at=c["at"],
                    )
                )
    financial = any(
        any(k in row for k in ["단가", "공급가액", "부가세", "합계"])
        for d in docs
        for row in [d["fields"], *d["items"]]
    )
    if scope == "일반" and (financial or kind in TYPES[:2]):
        raise HTTPException(422, "가격 문서입니다. 매입 또는 판매 등급을 선택하세요.")
    history = db.scalars(select(Run).where(Run.project_id == pid)).all()
    superseded = {x.previous for x in history}
    target = docs[0]
    order = val(target["fields"], "발주번호") or cfg["order"]
    serials = {
        norm(val(row, "시리얼")) for row in target["items"] if val(row, "시리얼")
    }
    cumulative = Counter()

    def accumulate(doc):
        for row in doc["items"]:
            key = norm(val(row, "모델") or val(row, "품명"))
            if key:
                cumulative[key] += number(val(row, "수량")) or 0

    def issue(key, hint, status="주의", actual="", expected=""):
        checks.append(
            dict(
                status=status,
                key=key,
                hint=hint,
                source="동일 프로젝트 이력",
                actual=str(actual),
                expected=str(expected),
                at="",
            )
        )

    for prior in history:
        if (
            prior.id == previous
            or prior.id in superseded
            or not allow(g, prior.payload["scope"])
        ):
            continue
        old = prior.payload["docs"][0]
        if old["hash"] == target["hash"]:
            issue("동일 원본", f"기존 검증 #{prior.id} 확인")
        if prior.payload["kind"] != kind:
            continue
        if kind == "발주서" and prior.payload["scope"] == scope:
            old_order = val(old["fields"], "발주번호") or prior.payload["context"].get(
                "발주번호"
            )
            if order and norm(order) == norm(old_order or ""):
                issue("발주번호 중복", f"기존 발주 #{prior.id}와 추가 발주 여부 확인")

            def signature(d):
                return sorted(
                    (
                        norm(val(x, "모델") or val(x, "품명")),
                        number(val(x, "수량")) or 0,
                        number(val(x, "단가")) or 0,
                    )
                    for x in d["items"]
                )

            items = signature(target)
            if items and all(all(i) for i in items) and items == signature(old):
                issue("동일 품목·수량·단가", f"발주 #{prior.id}와 중복 여부 확인")
        num = val(target["fields"], "문서번호")
        if num and num == val(old["fields"], "문서번호"):
            issue("문서번호 중복", f"기존 검증 #{prior.id} 확인")
        if not prior.review or kind not in ("납품확인서", "검수확인서"):
            continue
        if serials.intersection(norm(val(x, "시리얼")) for x in old["items"]):
            issue("시리얼 재사용", f"확인 이력 #{prior.id} 장비 대조")
        if (
            order
            and order
            == (val(old["fields"], "발주번호") or prior.payload["context"]["발주번호"])
            and prior.payload["scope"] == scope
        ):
            accumulate(old)
    if cumulative:
        accumulate(target)
        for ref in docs[1:]:
            limits = Counter()
            for row in ref["items"]:
                limits[norm(val(row, "모델") or val(row, "품명"))] += (
                    number(val(row, "수량")) or 0
                )
            for key, total in cumulative.items():
                if limits[key]:
                    issue(
                        key + " 검증 문서 누계",
                        "실제 분할 처리와 기준 범위 대조",
                        "주의" if total != limits[key] else "정상",
                        total,
                        limits[key],
                    )
    payload = dict(
        kind=kind, scope=scope, context=context, policy=policy, docs=docs, checks=checks
    )
    folder = None
    try:
        relative = (
            Path("Customers")
            / str(db.get(Project, pid).customer_id)
            / str(pid)
            / kind
            / uuid.uuid4().hex
        )
        folder = root() / relative
        folder.mkdir(parents=True)

        def write(filename, data):
            path = folder / filename
            with path.open("xb") as fp:
                fp.write(data)
                fp.flush()
                os.fsync(fp.fileno())
            if path.read_bytes() != data:
                raise OSError()

        for i, data in enumerate(blobs):
            filename = str(i) + "." + docs[i]["kind"]
            docs[i]["path"] = str(relative / filename)
            write(filename, data)
        write("result.json", json.dumps(payload, ensure_ascii=False).encode())
        r = Run(project_id=pid, author=u.id, previous=previous or None, payload=payload)
        db.add(r)
        db.flush()
        result = summary(r)
        log(db, u, request, "validate", r.id)
        return result
    except Exception as e:
        db.rollback()
        if folder and folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
        if isinstance(e, OSError):
            raise HTTPException(503, "파일 저장 실패. NAS 연결을 확인하세요.")
        raise


@router.get("/runs/{rid}")
def detail(rid: int, request: Request, db: Session = DB, u: User = USER):
    r, g = visible(db, u, rid)
    result = {
        **summary(r),
        **r.payload,
        "download": g.download,
        "canReview": g.role != "담당자" and u.id != r.author,
    }
    log(db, u, request, "result_view", rid)
    return result


@router.post("/runs/{rid}/review")
def review(
    rid: int,
    request: Request,
    note: str = Form(min_length=1, max_length=500),
    db: Session = DB,
    u: User = USER,
):
    r, g = visible(db, u, rid, True)
    if g.role == "담당자" or r.author == u.id:
        raise HTTPException(403, "다른 검토자가 확인해야 합니다.")
    if (
        not note.strip()
        or r.review
        or db.scalar(select(Run.id).where(Run.previous == rid))
        or any(x["status"] in ("오류", "확인 불가") for x in r.payload["checks"])
    ):
        raise HTTPException(
            409, "최신 결과의 오류·확인 불가를 해소하고 의견을 입력하세요."
        )
    r.review = dict(by=u.name, id=u.id, note=note, date=datetime.now(KST).isoformat())
    log(db, u, request, "validation_review", rid)
    return {"ok": True}


@router.get("/runs/{rid}/file/{idx}")
def download(rid: int, idx: int, request: Request, db: Session = DB, u: User = USER):
    r, g = visible(db, u, rid)
    if not g.download:
        raise HTTPException(403, "다운로드 권한이 없습니다.")
    if idx == -1:
        book = Workbook()
        sheet = book.active
        sheet.title = "검증 결과"
        sheet.append(
            ["판정", "검증 항목", "입력 위치", "입력값", "기준값", "근거", "조치"]
        )
        for row in r.payload["checks"]:
            sheet.append(
                [
                    str(row[k])
                    for k in [
                        "status",
                        "key",
                        "at",
                        "actual",
                        "expected",
                        "source",
                        "hint",
                    ]
                ]
            )
            for c in sheet[sheet.max_row]:
                c.data_type = "s"
        for col in "ABCDEFG":
            sheet.column_dimensions[col].width = 28
        buf = io.BytesIO()
        book.save(buf)
        data = buf.getvalue()
        name = f"result-{rid}.xlsx"
    elif 0 <= idx < len(r.payload["docs"]):
        doc = r.payload["docs"][idx]
        data = stored(doc)
        name = doc["name"]
    else:
        raise HTTPException(404)
    log(db, u, request, "validation_download", rid)
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(name),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
