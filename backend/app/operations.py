"""Internal registers. Only account managers can see combined financial data."""

import hashlib
import io
import uuid
import zipfile
from datetime import date, datetime
from typing import Literal

import docx
from fastapi import APIRouter, HTTPException, Request, Response
from lxml import etree
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inspect_docs import norm, number, val
from app.models import KST
from app.validator import DB, MANAGER, USER, Run, Settings, User, access, log, root

router = APIRouter(prefix="/api/validator")
forms = {"order": "ITNB_order.xlsx", "acceptance": "DB_acceptance.docx"}


class Entry(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    category: Literal[
        "매입",
        "판매",
        "비용",
        "발주",
        "납품",
        "장비",
        "라이선스",
        "유지보수",
        "RMA",
        "단종",
        "호환",
    ]
    model: str = Field(min_length=1, max_length=120)
    partner: str = Field(default="", max_length=120)
    ref: str = Field(default="", max_length=120)
    qty: int = Field(gt=0, le=1000000, strict=True)
    price: int = Field(ge=0, le=999999999999, strict=True)
    start: date
    end: date | None = None
    memo: str = Field(default="", max_length=300)


def check_entry(e, rows):
    c = e.category
    if e.end and e.end < e.start:
        raise HTTPException(422, "종료일은 시작일보다 빠를 수 없습니다.")
    if c in ("매입", "판매", "비용"):
        if not e.price or e.price * e.qty > 999999999999999 or not e.partner:
            raise HTTPException(
                422, "거래처와 양수 단가를 입력하고 총액을 15자리 이내로 맞추세요."
            )
    elif e.price:
        raise HTTPException(422, "금액은 매입·판매·비용 항목에만 입력하세요.")
    if c in ("장비", "RMA", "납품", "발주", "호환") and not e.ref:
        raise HTTPException(422, "식별번호를 입력하세요.")
    if c in ("라이선스", "유지보수", "단종") and not e.end:
        raise HTTPException(422, "만료일 또는 지원 종료일을 입력하세요.")
    if c in ("단종", "호환") and not e.memo:
        raise HTTPException(422, "제조사 자료의 출처를 기록하세요.")
    if c == "호환" and e.partner not in ("호환", "미지원"):
        raise HTTPException(422, "호환 또는 미지원으로 입력하세요.")
    same = [x for x in rows if x["category"] == c and norm(x["ref"]) == norm(e.ref)]
    if c == "장비" and (e.qty != 1 or same):
        raise HTTPException(409, "장비는 고유 시리얼 한 개씩 등록하세요.")
    if c in ("발주", "호환", "단종") and any(
        norm(x["model"]) == norm(e.model) for x in same
    ):
        raise HTTPException(
            409, "이미 등록된 번호와 모델입니다. 기존 내역을 수정하세요."
        )


def totals(rows):
    sums = {
        k: sum(x["qty"] * x["price"] for x in rows if x["category"] == k)
        for k in ("매입", "판매", "비용")
    }
    profit = sums["판매"] - sums["매입"] - sums["비용"]
    return {
        **sums,
        "이익": profit,
        "이익률": round(100 * profit / sums["판매"], 2) if sums["판매"] else None,
    }


@router.get("/operations")
def report(request: Request, db: Session = DB, u: User = MANAGER):
    projects = []
    for s in db.scalars(select(Settings).order_by(Settings.project_id)):
        rows = s.config.get("ledger", [])
        projects.append(
            dict(
                id=s.project_id,
                name=s.config["customer"] + " / " + s.config["name"],
                rows=rows,
                history=s.config.get("ledger_history", []),
                totals=totals(rows),
            )
        )
    prices = []
    runs = db.scalars(select(Run).order_by(Run.id.desc())).all()
    replaced = {r.previous for r in runs}
    for r in runs:
        p = r.payload
        if (
            not r.review
            or r.id in replaced
            or p["scope"] != "매입"
            or p["kind"] not in ("발주서", "견적서")
        ):
            continue
        d = p["docs"][0]
        for row in d["items"]:
            n = number(val(row, "단가"))
            if n and (val(row, "모델") or val(row, "품명")):
                prices.append(
                    dict(
                        model=val(row, "모델") or val(row, "품명"),
                        partner=val(d["fields"], "공급사")
                        or p["context"].get("공급사", ""),
                        price=str(n),
                        start=r.created.date().isoformat(),
                        ref=f"{p['kind']} #{r.id}",
                        pid=r.project_id,
                    )
                )
    log(db, u, request, "operations_view", u.id)
    return dict(
        projects=projects, prices=prices, today=datetime.now(KST).date().isoformat()
    )


@router.post("/operations/{pid}")
def record(
    pid: int,
    entry: Entry,
    request: Request,
    replace: str = "",
    db: Session = DB,
    u: User = MANAGER,
):
    s, _ = access(db, pid, u, True)
    original = s.config.get("ledger", [])
    rows = [x for x in original if x["id"] != replace]
    if replace and any(
        x["id"] == replace and x["category"] != entry.category for x in original
    ):
        raise HTTPException(422, "기존 기록의 유형을 변경할 수 없습니다.")
    if replace and len(rows) == len(original):
        raise HTTPException(409, "이미 변경된 항목입니다. 다시 조회하세요.")
    check_entry(entry, rows)
    data = entry.model_dump(mode="json")
    if any(all(x[k] == v for k, v in data.items()) for x in rows):
        raise HTTPException(
            409, "동일 내역이 있습니다. 별도 거래라면 메모나 번호로 구분하세요."
        )
    item = dict(
        **data, id=uuid.uuid4().hex, by=u.name, updated=datetime.now(KST).isoformat()
    )
    history = s.config.get("ledger_history", [])
    s.config = {
        **s.config,
        "ledger": [item, *rows],
        "ledger_history": history + [x for x in original if x["id"] == replace],
    }
    log(db, u, request, "ledger_edit" if replace else "ledger_add", pid)
    return item


class Line(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=75)
    qty: int = Field(gt=0, le=1000000, strict=True)
    price: int = Field(ge=0, le=999999999999, strict=True)


class Draft(BaseModel):
    issued: date
    lines: list[Line] = Field(min_length=1, max_length=2)


@router.post("/forms/{pid}/{kind}")
def generate(
    pid: int,
    kind: Literal["order", "acceptance"],
    data: Draft,
    request: Request,
    db: Session = DB,
    u: User = USER,
):
    s, g = access(db, pid, u)
    if not g.download or (kind == "order" and g.price not in ("매입", "매입·판매")):
        raise HTTPException(403, "다운로드 및 매입 권한을 확인하세요.")
    cfg = s.config
    path = root() / "Templates" / forms[kind]
    if not path.is_file():
        raise HTTPException(503, "사내 저장소의 Templates 폴더에 양식을 설치하세요.")
    template = path.read_bytes()
    digest = {
        "order": "801ed8558162ba5767336efb4baa6030be75676526bc1490269c67393452e984",
        "acceptance": "e535d4a5adaacc87ca4e20927660670a501d26d42eda86014e1822a04a6e6d30",
    }
    if hashlib.sha256(template).hexdigest() != digest[kind]:
        raise HTTPException(
            409, "기본 양식 버전이 다릅니다. 배포한 원본을 다시 설치하세요."
        )
    out = io.BytesIO()
    if kind == "order":
        if not cfg["supplier"] or not cfg["order"]:
            raise HTTPException(422, "프로젝트에 공급사와 발주번호를 먼저 등록하세요.")
        t = {"C4": data.issued.isoformat(), "C6": cfg["order"], "C7": cfg["supplier"]}
        total = 0
        for i, line in enumerate(data.lines, 21):
            if not line.price:
                raise HTTPException(422, "품목 단가를 입력하세요.")
            t[f"C{i}"] = line.name
            t[f"G{i}"] = line.qty
            t[f"H{i}"] = line.price
            t[f"K{i}"] = line.price * line.qty
            total += line.price * line.qty
        if total >= 90000000000000:
            raise HTTPException(422, "금액이 양식의 허용 범위를 초과합니다.")
        t["D18"], t["F18"], t["K18"] = total, total // 10, total + total // 10
        fill_sheet(template, t, out)
    else:
        if len(data.lines) != 1:
            raise HTTPException(422, "검수확인서에는 품목 한 건만 입력하세요.")
        w = docx.Document(io.BytesIO(template))
        t = w.tables[0]
        t.cell(3, 1).text = cfg["name"]
        t.cell(8, 1).text = data.lines[0].name
        t.cell(8, 6).text = str(data.lines[0].qty)
        w.save(out)
    log(db, u, request, "generate_" + kind, pid)
    return Response(
        out.getvalue(),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{forms[kind]}"'},
    )


def fill_sheet(template, values, out):
    # Modify only fixed input cells. Keep rich text, drawings, print areas and styles.
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with (
        zipfile.ZipFile(io.BytesIO(template)) as source,
        zipfile.ZipFile(out, "w") as dest,
    ):
        for entry in source.infolist():
            raw = source.read(entry)
            if entry.filename == "xl/worksheets/sheet1.xml":
                sheet = etree.fromstring(raw)
                for address, value in values.items():
                    c = sheet.find(f".//{ns}c[@r='{address}']")
                    if c is None:
                        raise HTTPException(409, "양식 입력 위치가 다릅니다.")
                    for child in list(c):
                        c.remove(child)
                    if isinstance(value, int):
                        c.set("t", "n")
                        etree.SubElement(c, ns + "v").text = str(value)
                    else:
                        c.set("t", "inlineStr")
                        etree.SubElement(
                            etree.SubElement(c, ns + "is"), ns + "t"
                        ).text = value
                raw = etree.tostring(sheet, encoding="utf-8")
            dest.writestr(entry, raw)


@router.get("/ledger.xlsx")
def ledger_export(request: Request, db: Session = DB, u: User = MANAGER):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    book = Workbook()
    book.remove(book.active)
    projects = db.scalars(select(Settings).order_by(Settings.project_id)).all()
    for quarterly in (False, True):
        sheet = book.create_sheet("분기별 실적" if quarterly else "월별 실적")
        sheet.append(
            ["기간", "고객사", "프로젝트", "판매", "매입", "비용", "이익", "이익률"]
        )
        for project in projects:
            cfg = project.config
            groups = {}
            for r in cfg.get("ledger", []):
                if r["category"] not in ("매입", "판매", "비용"):
                    continue
                d = date.fromisoformat(r["start"])
                period = (
                    f"{d.year} Q{(d.month - 1) // 3 + 1}"
                    if quarterly
                    else d.strftime("%Y-%m")
                )
                groups.setdefault(period, []).append(r)
            for period in sorted(groups):
                sums = totals(groups[period])
                sheet.append(
                    [
                        period,
                        cfg["customer"],
                        cfg["name"],
                        sums["판매"],
                        sums["매입"],
                        sums["비용"],
                        sums["이익"],
                        sums["이익"] / sums["판매"] if sums["판매"] else None,
                    ]
                )
                for cell in sheet[sheet.max_row]:
                    if cell.column <= 3:
                        cell.data_type = "s"
                    else:
                        cell.number_format = (
                            "0.00%" if cell.column == 8 else '#,##0;[Red](#,##0);"-"'
                        )
        for c in sheet[1]:
            c.fill = PatternFill("solid", fgColor="153552")
            c.font = Font(color="FFFFFF", bold=True)
            sheet.column_dimensions[c.column_letter].width = (
                32 if c.column in (2, 3) else 20
            )
        sheet.freeze_panes = "D2"
        sheet.auto_filter.ref = sheet.dimensions
    out = io.BytesIO()
    book.save(out)
    log(db, u, request, "ledger_export", u.id)
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=ITNB-performance.xlsx"},
    )
