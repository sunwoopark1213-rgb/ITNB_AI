from datetime import date
from io import BytesIO
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_db, require_roles
from app.models import Customer, Document, DocumentItem, User
from app.work import find, save
from app.pdf import build_pdf

router = APIRouter(prefix="/api/documents", tags=["documents"])

# DEMO 값. 실제 공급자 정보는 운영 전에 설정으로 분리
SUPPLIER = "DEMO 공급자 (사업자등록번호 000-00-00000)"
Kind = Literal["quote", "delivery"]


class ItemIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, from_attributes=True)

    name: str = Field(min_length=1, max_length=200)
    spec: str | None = Field(default=None, max_length=200)
    quantity: int = Field(ge=1, le=10_000)
    unit_price: int = Field(ge=0, le=1_000_000_000)


class ItemOut(ItemIn):
    amount: int


class DocumentIn(BaseModel):
    kind: Kind
    customer_id: int
    issue_date: date
    tax_type: Literal["taxable", "zero"] = "taxable"
    memo: str | None = Field(default=None, max_length=2000)
    items: list[ItemIn] = Field(min_length=1, max_length=100)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    number: str
    customer_id: int | None
    customer_name: str
    issue_date: date
    tax_type: str
    status: str
    supply_amount: int
    vat_amount: int
    total_amount: int
    memo: str | None
    source_id: int | None
    items: list[ItemOut]


def make_number(document: Document) -> str:
    prefix = "Q" if document.kind == "quote" else "D"
    return f"{prefix}-{document.issue_date:%Y%m%d}-{document.id:04d}"


def apply_input(db: Session, document: Document, data: DocumentIn):
    customer = db.get(Customer, data.customer_id)
    unchanged = data.customer_id == document.customer_id
    if customer is None or (not customer.is_active and not unchanged):
        raise HTTPException(status_code=422, detail="고객사가 없습니다.")

    supply = sum(item.quantity * item.unit_price for item in data.items)
    vat = supply // 10 if data.tax_type == "taxable" else 0

    document.kind = data.kind
    document.customer_id = customer.id
    document.customer_name = customer.name
    document.issue_date = data.issue_date
    document.tax_type = data.tax_type
    document.memo = data.memo
    document.supply_amount = supply
    document.vat_amount = vat
    document.total_amount = supply + vat
    document.items = [DocumentItem(**item.model_dump()) for item in data.items]


def find_locked(db: Session, document_id: int) -> Document:
    document = db.get(Document, document_id, with_for_update=True)
    if document is None or not document.is_active:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    return document


def require_draft(document: Document):
    if document.status != "draft":
        raise HTTPException(status_code=409, detail="발행된 문서는 바꿀 수 없습니다.")


def put(sheet, row, column, value):
    cell = sheet.cell(row=row, column=column, value=value)
    if isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell.data_type = "s"  # 입력값이 수식으로 실행되지 않게 함
    return cell


def build_excel(document: Document) -> bytes:
    title = "견적서" if document.kind == "quote" else "납품서"
    book = Workbook()
    sheet = book.active
    sheet.title = title
    for letter, width in zip("ABCDE", (32, 20, 10, 16, 18)):
        sheet.column_dimensions[letter].width = width

    sheet.merge_cells("A1:E1")
    heading = put(sheet, 1, 1, " ".join(title))
    heading.font = Font(size=22, bold=True)
    heading.alignment = Alignment(horizontal="center")

    info = [
        ("문서번호", document.number),
        ("작성일", document.issue_date.isoformat()),
        ("수신", f"{document.customer_name} 귀중"),
        ("공급자", SUPPLIER),
    ]
    for row, (label, value) in enumerate(info, start=3):
        put(sheet, row, 1, label).font = Font(bold=True)
        put(sheet, row, 2, value)

    line = Side(style="thin", color="999999")
    border = Border(left=line, right=line, top=line, bottom=line)
    for column, label in enumerate(("품명", "규격", "수량", "단가", "금액"), start=1):
        cell = put(sheet, 8, column, label)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DCE6F1")
        cell.border = border

    row = 9
    for item in document.items:
        values = (item.name, item.spec, item.quantity, item.unit_price, item.amount)
        for column, value in enumerate(values, start=1):
            cell = put(sheet, row, column, value)
            cell.border = border
            if column >= 3:
                cell.number_format = "#,##0"
        row += 1

    totals = [
        ("공급가액", document.supply_amount),
        ("부가세", document.vat_amount),
        ("합계", document.total_amount),
    ]
    for label, value in totals:
        row += 1
        put(sheet, row, 4, label).font = Font(bold=True)
        put(sheet, row, 5, value).number_format = "#,##0"

    row += 2
    put(
        sheet,
        row,
        1,
        "유효기간: 작성일로부터 30일"
        if document.kind == "quote"
        else "인수자:                    (서명)",
    )
    if document.memo:
        put(sheet, row + 1, 1, f"비고: {document.memo}")
    if document.status == "draft":
        put(sheet, row + 2, 1, "※ 초안 (발행 전)")

    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToHeight = 0
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


@router.get("", response_model=list[DocumentOut])
def list_documents(
    kind: Kind | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Document).where(Document.is_active)
    if kind:
        query = query.where(Document.kind == kind)
    query = query.order_by(Document.id.desc()).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return find(db, Document, document_id)


@router.post("", response_model=DocumentOut, status_code=201)
def create_document(
    data: DocumentIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = Document(status="draft", created_by=user.id)
    apply_input(db, document, data)
    db.add(document)
    db.flush()
    document.number = make_number(document)
    return save(db, document, DocumentOut, "document", "create", request, user)


@router.put("/{document_id}", response_model=DocumentOut)
def update_document(
    document_id: int,
    data: DocumentIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = find_locked(db, document_id)
    require_draft(document)
    apply_input(db, document, data)
    document.number = make_number(document)
    return save(db, document, DocumentOut, "document", "update", request, user)


@router.post("/{document_id}/issue", response_model=DocumentOut)
def issue_document(
    document_id: int,
    request: Request,
    user: User = Depends(require_roles("admin", "executive")),
    db: Session = Depends(get_db),
):
    document = find_locked(db, document_id)
    require_draft(document)
    document.status = "issued"
    return save(db, document, DocumentOut, "document", "issue", request, user)


@router.post("/{document_id}/delivery", response_model=DocumentOut, status_code=201)
def create_delivery(
    document_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    source = find_locked(db, document_id)
    if source.kind != "quote" or source.status != "issued":
        raise HTTPException(status_code=409, detail="발행된 견적서만 가능합니다.")
    exists = db.scalar(
        select(Document.id)
        .where(Document.source_id == source.id, Document.is_active)
        .limit(1)
    )
    if exists:
        raise HTTPException(status_code=409, detail="이미 납품서가 있습니다.")

    delivery = Document(
        kind="delivery",
        status="draft",
        source_id=source.id,
        created_by=user.id,
        customer_id=source.customer_id,
        customer_name=source.customer_name,
        issue_date=date.today(),
        tax_type=source.tax_type,
        memo=source.memo,
        supply_amount=source.supply_amount,
        vat_amount=source.vat_amount,
        total_amount=source.total_amount,
        items=[
            DocumentItem(
                name=item.name,
                spec=item.spec,
                quantity=item.quantity,
                unit_price=item.unit_price,
            )
            for item in source.items
        ],
    )
    db.add(delivery)
    db.flush()
    delivery.number = make_number(delivery)
    return save(db, delivery, DocumentOut, "document", "create", request, user)


@router.delete("/{document_id}", status_code=204)
def delete_document(
    document_id: int,
    request: Request,
    user: User = Depends(require_roles("admin", "executive")),
    db: Session = Depends(get_db),
):
    document = find_locked(db, document_id)
    require_draft(document)
    document.is_active = False
    save(db, document, DocumentOut, "document", "delete", request, user)
    return Response(status_code=204)


@router.get("/{document_id}/excel")
def download_excel(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = find(db, Document, document_id)
    return Response(
        content=build_excel(document),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{document.number}.xlsx"'
        },
    )


@router.get("/{document_id}/pdf")
def download_pdf(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = find(db, Document, document_id)
    return Response(
        content=build_pdf(document, SUPPLIER),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{document.number}.pdf"'
        },
    )