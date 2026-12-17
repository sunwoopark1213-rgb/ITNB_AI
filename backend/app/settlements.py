from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.auth import get_db, require_roles
from app.checks import CheckResult, Issue
from app.checks import result as check_result
from app.models import (
    KST, Attachment, Customer, Document, PurchaseOrder, Settlement, Supplier,
    Transaction, User,
)
from app.work import find, save

router = APIRouter(prefix="/api", tags=["settlements"])
manager = require_roles("admin", "executive")
MONEY = 10**13
Kind = Literal["receivable", "payable"]
State = Literal["unpaid", "partial", "paid", "cancelled"]
AGING = ["기한 전·기한 없음", "1~30일", "31~60일", "61~90일", "90일 초과"]


def today() -> date:
    return datetime.now(KST).date()


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tx_date: date
    direction: str
    amount: int
    counterparty: str
    settlement_id: int | None
    settlement_title: str | None
    evidence_file_id: int | None
    evidence_file_name: str | None
    memo: str | None


class SettlementIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    kind: Kind
    title: str = Field(min_length=1, max_length=200)
    customer_id: int | None = None
    supplier_id: int | None = None
    document_id: int | None = None
    purchase_order_id: int | None = None
    invoice_file_id: int | None = None
    amount: int | None = Field(default=None, gt=0, le=MONEY)
    due_date: date | None = None
    memo: str | None = Field(default=None, max_length=2000)

    @field_validator("memo")
    @classmethod
    def empty_to_none(cls, value):
        return value or None

    @model_validator(mode="after")
    def check_kind(self):
        if self.kind == "receivable" and (
            self.supplier_id is not None or self.purchase_order_id is not None
        ):
            raise ValueError("받을 돈에는 공급사·발주서를 연결할 수 없습니다.")
        if self.kind == "payable" and (
            self.customer_id is not None or self.document_id is not None
        ):
            raise ValueError("줄 돈에는 고객사·문서를 연결할 수 없습니다.")
        return self


class SettlementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    title: str
    customer_id: int | None
    supplier_id: int | None
    counterparty_name: str
    document_id: int | None
    document_number: str | None
    purchase_order_id: int | None
    purchase_order_number: str | None
    invoice_file_id: int | None
    invoice_file_name: str | None
    amount: int
    paid_amount: int
    outstanding: int
    state: str
    is_overdue: bool
    due_date: date | None
    status: str
    memo: str | None


class SettlementDetail(SettlementOut):
    transactions: list[TransactionOut]


class TransactionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    tx_date: date
    direction: Literal["deposit", "withdrawal"]
    amount: int = Field(gt=0, le=MONEY)
    counterparty: str | None = Field(default=None, max_length=200)
    settlement_id: int | None = None
    evidence_file_id: int | None = None
    memo: str | None = Field(default=None, max_length=2000)

    @field_validator("counterparty", "memo")
    @classmethod
    def empty_to_none(cls, value):
        return value or None


class KindSummary(BaseModel):
    count: int
    amount: int
    paid: int
    outstanding: int
    overdue_outstanding: int


class AgingRow(BaseModel):
    label: str
    count: int
    outstanding: int


class PartyRow(BaseModel):
    name: str
    outstanding: int
    overdue: int


class Summary(BaseModel):
    as_of: date
    source: str
    receivable: KindSummary
    payable: KindSummary
    aging: list[AgingRow]
    top_receivables: list[PartyRow]


def paid_subquery():
    return (
        select(func.coalesce(func.sum(Transaction.amount), 0))
        .where(Transaction.settlement_id == Settlement.id, Transaction.is_active)
        .correlate(Settlement)
        .scalar_subquery()
    )


def find_settlement(db: Session, settlement_id: int, lock=False) -> Settlement:
    settlement = db.get(Settlement, settlement_id, with_for_update=lock)
    if settlement is None:
        raise HTTPException(status_code=404, detail="정산 대상을 찾을 수 없습니다.")
    return settlement


def apply_input(db: Session, settlement: Settlement, data: SettlementIn):
    amount = data.amount
    if data.kind == "receivable":
        document = None
        if data.document_id is not None:
            document = db.get(Document, data.document_id)
            changed = data.document_id != settlement.document_id
            if document is None or (
                changed and (not document.is_active or document.kind not in ("quote", "delivery"))
            ):
                raise HTTPException(status_code=422, detail="견적서·납품서만 연결할 수 있습니다.")
        if (
            document and data.customer_id and document.customer_id
            and data.customer_id != document.customer_id
        ):
            raise HTTPException(status_code=422, detail="고객사가 연결한 문서의 고객사와 다릅니다.")
        customer_id = data.customer_id or (document.customer_id if document else None)
        if customer_id is None:
            raise HTTPException(status_code=422, detail="고객사를 선택하세요.")
        customer = db.get(Customer, customer_id)
        if customer is None or (not customer.is_active and customer_id != settlement.customer_id):
            raise HTTPException(status_code=422, detail="고객사를 확인하세요.")
        if amount is None and document:
            amount = document.total_amount
        settlement.customer_id, settlement.supplier_id = customer.id, None
        settlement.counterparty_name = customer.name
        settlement.document_id, settlement.purchase_order_id = data.document_id, None
    else:
        order = None
        if data.purchase_order_id is not None:
            order = db.get(PurchaseOrder, data.purchase_order_id)
            changed = data.purchase_order_id != settlement.purchase_order_id
            if order is None or (changed and order.status == "cancelled"):
                raise HTTPException(status_code=422, detail="발주서를 확인하세요.")
        if order and data.supplier_id and order.supplier_id and data.supplier_id != order.supplier_id:
            raise HTTPException(status_code=422, detail="공급사가 발주서의 공급사와 다릅니다.")
        supplier_id = data.supplier_id or (order.supplier_id if order else None)
        if supplier_id is None:
            raise HTTPException(status_code=422, detail="공급사를 선택하세요.")
        supplier = db.get(Supplier, supplier_id)
        if supplier is None or (not supplier.is_active and supplier_id != settlement.supplier_id):
            raise HTTPException(status_code=422, detail="공급사를 확인하세요.")
        if amount is None and order:
            amount = order.total_amount
        settlement.supplier_id, settlement.customer_id = supplier.id, None
        settlement.counterparty_name = supplier.name
        settlement.purchase_order_id, settlement.document_id = data.purchase_order_id, None

    if amount is None:
        raise HTTPException(status_code=422, detail="금액을 입력하세요.")
    paid = settlement.paid_amount
    if amount < paid:
        raise HTTPException(
            status_code=409,
            detail=f"이미 처리된 금액({paid:,}원)보다 작게 바꿀 수 없습니다.",
        )
    if data.invoice_file_id not in (None, settlement.invoice_file_id):
        invoice = db.get(Attachment, data.invoice_file_id)
        if invoice is None or not invoice.is_active or invoice.category != "tax_invoice":
            raise HTTPException(status_code=422, detail="세금계산서 파일을 확인하세요.")
    settlement.invoice_file_id = data.invoice_file_id
    settlement.kind, settlement.title, settlement.amount = data.kind, data.title, amount
    settlement.due_date, settlement.memo = data.due_date, data.memo


def check_evidence(db: Session, file_id, current_id=None):
    if file_id is None or file_id == current_id:
        return
    attachment = db.get(Attachment, file_id)
    if attachment is None or not attachment.is_active:
        raise HTTPException(status_code=422, detail="증빙 파일을 확인하세요.")


def link_settlement(db: Session, data: TransactionIn, transaction=None):
    if data.settlement_id is None:
        return None
    settlement = db.get(Settlement, data.settlement_id, with_for_update=True)
    if settlement is None:
        raise HTTPException(status_code=422, detail="정산 대상을 찾을 수 없습니다.")
    if settlement.status != "open":
        raise HTTPException(status_code=409, detail="취소된 정산 대상에는 연결할 수 없습니다.")
    expected = "deposit" if settlement.kind == "receivable" else "withdrawal"
    if data.direction != expected:
        raise HTTPException(
            status_code=409,
            detail="받을 돈에는 입금만, 줄 돈에는 출금만 연결할 수 있습니다.",
        )
    other = sum(
        t.amount
        for t in settlement.entries
        if t.is_active and (transaction is None or t.id != transaction.id)
    )
    if other + data.amount > settlement.amount:
        raise HTTPException(
            status_code=409,
            detail=f"정산 금액({settlement.amount:,}원)을 넘습니다. 현재 {other:,}원이 처리되어 있습니다.",
        )
    return settlement


def apply_transaction(db: Session, transaction: Transaction, data: TransactionIn):
    if data.tx_date > today():
        raise HTTPException(status_code=422, detail="거래일에는 미래 날짜를 입력할 수 없습니다.")
    settlement = link_settlement(db, data, transaction)
    check_evidence(db, data.evidence_file_id, transaction.evidence_file_id)
    counterparty = data.counterparty or (settlement.counterparty_name if settlement else None)
    if not counterparty:
        raise HTTPException(status_code=422, detail="거래 상대방을 입력하세요.")
    transaction.tx_date, transaction.direction = data.tx_date, data.direction
    transaction.amount, transaction.counterparty = data.amount, counterparty
    transaction.settlement_id = data.settlement_id
    transaction.evidence_file_id, transaction.memo = data.evidence_file_id, data.memo


@router.get("/settlements", response_model=list[SettlementOut])
def list_settlements(
    kind: Kind | None = None,
    state: State | None = None,
    overdue: bool | None = None,
    customer_id: int | None = None,
    supplier_id: int | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    paid = paid_subquery()
    query = select(Settlement).where(
        Settlement.status == ("cancelled" if state == "cancelled" else "open")
    )
    if kind:
        query = query.where(Settlement.kind == kind)
    if customer_id is not None:
        query = query.where(Settlement.customer_id == customer_id)
    if supplier_id is not None:
        query = query.where(Settlement.supplier_id == supplier_id)
    if state == "unpaid":
        query = query.where(paid == 0)
    elif state == "partial":
        query = query.where(paid > 0, paid < Settlement.amount)
    elif state == "paid":
        query = query.where(paid >= Settlement.amount)
    if overdue:
        query = query.where(Settlement.due_date < today(), paid < Settlement.amount)
    query = query.order_by(Settlement.due_date.asc().nulls_last(), Settlement.id.desc())
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.get("/settlements/summary", response_model=Summary)
def summary(user: User = Depends(manager), db: Session = Depends(get_db)):
    now = today()
    paid = func.coalesce(func.sum(Transaction.amount), 0)
    rows = db.execute(
        select(
            Settlement.kind, Settlement.counterparty_name, Settlement.amount,
            Settlement.due_date, paid,
        )
        .outerjoin(
            Transaction,
            and_(Transaction.settlement_id == Settlement.id, Transaction.is_active),
        )
        .where(Settlement.status == "open")
        .group_by(Settlement.id)
    ).all()

    totals = {
        kind: {"count": 0, "amount": 0, "paid": 0, "outstanding": 0, "overdue": 0}
        for kind in ("receivable", "payable")
    }
    aging = {label: [0, 0] for label in AGING}
    parties = {}
    for kind, name, amount, due, paid_amount in rows:
        outstanding = max(amount - paid_amount, 0)
        late = outstanding > 0 and due is not None and due < now
        total = totals[kind]
        total["count"] += 1
        total["amount"] += amount
        total["paid"] += min(paid_amount, amount)
        total["outstanding"] += outstanding
        total["overdue"] += outstanding if late else 0
        if kind != "receivable" or outstanding == 0:
            continue
        days = (now - due).days if late else 0
        label = (
            AGING[0] if days <= 0 else AGING[1] if days <= 30
            else AGING[2] if days <= 60 else AGING[3] if days <= 90 else AGING[4]
        )
        aging[label][0] += 1
        aging[label][1] += outstanding
        party = parties.setdefault(name, [0, 0])
        party[0] += outstanding
        party[1] += outstanding if late else 0

    def kind_summary(kind):
        total = totals[kind]
        return KindSummary(
            count=total["count"], amount=total["amount"], paid=total["paid"],
            outstanding=total["outstanding"], overdue_outstanding=total["overdue"],
        )

    top = sorted(parties.items(), key=lambda item: item[1][0], reverse=True)[:5]
    return Summary(
        as_of=now,
        source="정산 대상·입출금 내역 DB (취소 제외, 입력된 내역 기준)",
        receivable=kind_summary("receivable"),
        payable=kind_summary("payable"),
        aging=[AgingRow(label=l, count=v[0], outstanding=v[1]) for l, v in aging.items()],
        top_receivables=[PartyRow(name=n, outstanding=v[0], overdue=v[1]) for n, v in top],
    )


@router.get("/settlements/{settlement_id}", response_model=SettlementDetail)
def get_settlement(
    settlement_id: int, user: User = Depends(manager), db: Session = Depends(get_db)
):
    return find_settlement(db, settlement_id)


@router.post("/settlements", response_model=SettlementDetail, status_code=201)
def create_settlement(
    data: SettlementIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    settlement = Settlement(status="open", created_by=user.id)
    apply_input(db, settlement, data)
    db.add(settlement)
    return save(db, settlement, SettlementDetail, "settlement", "create", request, user)


@router.put("/settlements/{settlement_id}", response_model=SettlementDetail)
def update_settlement(
    settlement_id: int, data: SettlementIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    settlement = find_settlement(db, settlement_id, lock=True)
    if settlement.status != "open":
        raise HTTPException(status_code=409, detail="취소된 정산 대상은 수정할 수 없습니다.")
    if data.kind != settlement.kind:
        raise HTTPException(status_code=409, detail="받을 돈과 줄 돈은 서로 바꿀 수 없습니다.")
    apply_input(db, settlement, data)
    return save(db, settlement, SettlementDetail, "settlement", "update", request, user)


@router.post("/settlements/{settlement_id}/cancel", response_model=SettlementDetail)
def cancel_settlement(
    settlement_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    settlement = find_settlement(db, settlement_id, lock=True)
    if settlement.status != "open":
        raise HTTPException(status_code=409, detail="이미 취소되었습니다.")
    if settlement.paid_amount > 0:
        raise HTTPException(
            status_code=409,
            detail="입출금 내역이 연결되어 있어 취소할 수 없습니다. 내역을 삭제하거나 연결을 해제하세요.",
        )
    settlement.status = "cancelled"
    return save(db, settlement, SettlementDetail, "settlement", "cancel", request, user)


@router.get("/settlements/{settlement_id}/check", response_model=CheckResult)
def check_settlement(
    settlement_id: int, user: User = Depends(manager), db: Session = Depends(get_db)
):
    settlement = find_settlement(db, settlement_id)
    issues = []

    def error(message):
        issues.append(Issue(level="error", message=message))

    def warn(message):
        issues.append(Issue(level="warning", message=message))

    if settlement.status == "cancelled":
        warn("취소된 정산 대상입니다.")
    if settlement.paid_amount > settlement.amount:
        error("처리된 금액이 정산 금액보다 큽니다.")
    if settlement.is_overdue:
        warn(
            f"기한({settlement.due_date})이 지났습니다. "
            f"남은 금액 {settlement.outstanding:,}원"
        )

    document, order = settlement.document, settlement.purchase_order
    source = document or order
    if source is None:
        warn("연결된 문서(또는 발주서)가 없습니다.")
    else:
        label = "문서" if document else "발주서"
        if source.total_amount != settlement.amount:
            warn(
                f"정산 금액({settlement.amount:,}원)이 연결한 {label} 합계"
                f"({source.total_amount:,}원)와 다릅니다."
            )
        if document is not None and document.status == "draft":
            warn("연결한 문서가 아직 발행되지 않았습니다.")
        if order is not None and order.status in ("draft", "pending"):
            warn("연결한 발주서가 아직 발주 완료 전입니다.")
        start = document.issue_date if document else order.order_date
        for item in settlement.transactions:
            if item.tx_date < start:
                warn(f"{item.tx_date} 거래가 {label} 작성일({start})보다 앞섭니다.")

    invoice = settlement.invoice_file
    if invoice is None:
        warn("필수 서류 누락: 세금계산서가 연결되지 않았습니다.")
    elif invoice.supply_amount is not None and invoice.vat_amount is not None:
        total = invoice.supply_amount + invoice.vat_amount
        if total != settlement.amount:
            error(f"세금계산서 합계({total:,}원)가 정산 금액과 다릅니다.")
    return check_result(issues)


@router.get("/transactions", response_model=list[TransactionOut])
def list_transactions(
    direction: Literal["deposit", "withdrawal"] | None = None,
    settlement_id: int | None = None,
    unlinked: bool = False,
    month: str | None = Query(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    query = select(Transaction).where(Transaction.is_active)
    if direction:
        query = query.where(Transaction.direction == direction)
    if settlement_id is not None:
        query = query.where(Transaction.settlement_id == settlement_id)
    if unlinked:
        query = query.where(Transaction.settlement_id.is_(None))
    if month:
        year, number = map(int, month.split("-"))
        start = date(year, number, 1)
        end = date(year + (number == 12), number % 12 + 1, 1)
        query = query.where(Transaction.tx_date >= start, Transaction.tx_date < end)
    query = query.order_by(Transaction.tx_date.desc(), Transaction.id.desc())
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.post("/transactions", response_model=TransactionOut, status_code=201)
def create_transaction(
    data: TransactionIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    transaction = Transaction(is_active=True, created_by=user.id)
    apply_transaction(db, transaction, data)
    db.add(transaction)
    return save(db, transaction, TransactionOut, "transaction", "create", request, user)


@router.put("/transactions/{transaction_id}", response_model=TransactionOut)
def update_transaction(
    transaction_id: int, data: TransactionIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    transaction = find(db, Transaction, transaction_id)
    apply_transaction(db, transaction, data)
    return save(db, transaction, TransactionOut, "transaction", "update", request, user)


@router.delete("/transactions/{transaction_id}", status_code=204)
def delete_transaction(
    transaction_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    transaction = find(db, Transaction, transaction_id)
    transaction.is_active = False
    save(db, transaction, TransactionOut, "transaction", "delete", request, user)
    return Response(status_code=204)