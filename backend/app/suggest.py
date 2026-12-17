import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_db
from app.emails import find_own
from app.generated import load_context
from app.models import PurchaseOrder, User
from app.template_analysis import has_keyword, norm

router = APIRouter(prefix="/api/suggest", tags=["suggest"])

QTY = ("수량", "QTY", "Q'TY")
PRICE = ("단가",)
AMOUNT = ("금액", "합계")
MODEL = ("모델", "품번", "규격", "MODEL")
DETAIL = ("상세", "내역", "품명", "품목", "DESCRIPTION")
SYNONYMS = [
    ("수신", "수신처", "거래처", "업체명", "상호", "공급사", "공급업체"),
    ("부서", "소속", "부서명"),
    ("담당", "담당자", "성명", "이름"),
    ("전화번호", "전화", "연락처", "TEL", "휴대폰", "핸드폰"),
    ("납품일자", "납품일", "납기", "납기일", "희망납기"),
    ("납품장소", "납품처", "배송지", "납품주소", "설치장소"),
    ("결제조건", "결제", "지급조건", "대금조건"),
    ("발주일", "발주일자", "작성일", "작성일자", "일자", "날짜"),
    ("발주번호", "문서번호", "NO", "번호"),
    ("납품조건", "인도조건"),
    ("프로젝트", "프로젝트명", "건명"),
    ("고객사", "최종고객"),
    ("비고", "메모", "특기사항"),
]
KV = re.compile(r"^\s*[-*•·\[(]*\s*([^:：\n]{1,30}?)\s*[\])]?\s*[:：]\s*(.+?)\s*$")
ITEM_LINE = re.compile(
    r"^\s*(?:[-*•·]|\d+[.)])?\s*(.{2,80}?)\s*(?:[xX×*]\s*)?(\d[\d,]{0,6})"
    r"\s*(개|EA|ea|Ea|대|SET|set|PCS|pcs|식)\s*$"
)
DATE = re.compile(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")


class SuggestIn(BaseModel):
    template_id: int
    source_id: int


class Suggestion(BaseModel):
    values: dict[str, str]
    items: list[dict[str, str]]
    tax_type: str | None
    notes: list[str]
    source: str


def parse_date(text: str) -> str | None:
    match = DATE.search(text)
    if not match:
        return None
    try:
        return date(*(int(part) for part in match.groups())).isoformat()
    except ValueError:
        return None


def canonical(label: str) -> str:
    normalized = norm(label)
    for group in SYNONYMS:
        if normalized in {norm(name) for name in group}:
            return norm(group[0])
    return normalized


def classify(name: str) -> str:
    if norm(name) == "NO":
        return "no"
    for kind, words in (
        ("qty", QTY), ("price", PRICE), ("amount", AMOUNT),
        ("model", MODEL), ("detail", DETAIL),
    ):
        if has_keyword(name, words):
            return kind
    return "other"


def template_parts(version):
    tables = version.analysis.get("item_placeholders") or []
    columns = [c["name"] for c in tables[0]["columns"]] if tables else []
    capacity = tables[0]["capacity"] if tables else 0
    return version.fields, columns, capacity


def unfilled(fields, values):
    missing = [f["label"] for f in fields if not values.get(f["label"]) and not f.get("role")]
    return ["직접 입력이 필요한 항목: " + ", ".join(missing)] if missing else []


def order_items(order, columns):
    kinds = {name: classify(name) for name in columns}
    has_model = "model" in kinds.values()
    has_detail = "detail" in kinds.values()
    rows = []
    for item in order.items:
        spec = item.spec or ""
        row = {}
        for name, kind in kinds.items():
            if kind == "qty":
                row[name] = str(item.quantity)
            elif kind == "price" and item.unit_price > 0:
                row[name] = str(item.unit_price)
            elif kind == "model":
                if spec and has_detail:
                    row[name] = spec
                elif not has_detail:
                    row[name] = f"{item.name} ({spec})" if spec else item.name
            elif kind == "detail":
                row[name] = item.name if has_model or not spec else f"{item.name} ({spec})"
        rows.append(row)
    return rows


@router.post("/order", response_model=Suggestion)
def from_order(
    data: SuggestIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _, version, _ = load_context(db, data.template_id)
    order = db.get(PurchaseOrder, data.source_id)
    if order is None:
        raise HTTPException(status_code=404, detail="발주서를 찾을 수 없습니다.")
    fields, columns, capacity = template_parts(version)

    known = {
        canonical("수신"): order.supplier_name,
        canonical("납품일자"): order.delivery_date.isoformat() if order.delivery_date else "",
        canonical("발주일"): order.order_date.isoformat(),
        canonical("발주번호"): order.number,
        canonical("납품조건"): order.delivery_terms or "",
        canonical("프로젝트"): order.project_name or "",
        canonical("고객사"): order.customer_name or "",
        canonical("비고"): order.memo or "",
    }
    values = {}
    for field in fields:
        value = known.get(canonical(field["label"]), "")
        if value:
            values[field["label"]] = value

    items, notes = [], []
    if columns:
        items = order_items(order, columns)
        if len(items) > capacity:
            notes.append(f"발주서 품목 {len(items)}줄이 양식의 {capacity}줄보다 많습니다.")
    elif order.items:
        notes.append("이 양식에는 품목표가 없어 품목은 가져오지 않았습니다.")
    notes += unfilled(fields, values)
    return Suggestion(
        values=values, items=items, tax_type=order.tax_type, notes=notes, source=order.number
    )


@router.post("/email", response_model=Suggestion)
def from_email(
    data: SuggestIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _, version, _ = load_context(db, data.template_id)
    mail = find_own(db, data.source_id, user)  # 본인 메일만 사용
    fields, columns, capacity = template_parts(version)

    wanted = {}
    for field in fields:
        wanted.setdefault(canonical(field["label"]), field["label"])
    values, lines = {}, []
    for line in mail.body[:20000].splitlines()[:400]:
        text = line.strip()
        if not text or text.startswith(">"):
            continue
        pair = KV.match(text)
        if pair:
            label = wanted.get(canonical(pair.group(1)))
            if label and label not in values:
                values[label] = pair.group(2).strip()[:200]
            continue
        item = ITEM_LINE.match(text)
        if item:
            lines.append((item.group(1).strip(" -*·•"), item.group(2).replace(",", "")))

    notes = ["메일 본문에서 찾은 값만 채웠습니다. 모든 내용을 직접 확인하세요."]
    for label, raw in list(values.items()):
        normalized = norm(label)
        if normalized.endswith(("일", "일자")) or "납기" in normalized:
            parsed = parse_date(raw)
            if parsed:
                values[label] = parsed
            else:
                notes.append(f"{label}: 날짜 형식을 확인하세요. ({raw})")

    kinds = {name: classify(name) for name in columns}
    detail = next((n for n, k in kinds.items() if k == "detail"), None) or next(
        (n for n, k in kinds.items() if k == "model"), None
    )
    qty = next((n for n, k in kinds.items() if k == "qty"), None)
    items = []
    for head, quantity in lines[:30]:
        row = {}
        if detail:
            row[detail] = head
        if qty:
            row[qty] = quantity
        if row:
            items.append(row)
    if lines and not columns:
        notes.append("이 양식에는 품목표가 없어 메일의 품목 줄은 가져오지 않았습니다.")
    if items:
        notes.append(f"품목 {len(items)}줄은 문장에서 추측했습니다. 반드시 확인하세요.")
        if any(k == "price" for k in kinds.values()):
            notes.append("단가는 메일에서 찾지 않았습니다. 직접 입력하세요.")
        if len(items) > capacity:
            notes.append(f"품목이 양식의 {capacity}줄보다 많습니다.")
    notes += unfilled(fields, values)
    return Suggestion(values=values, items=items, tax_type=None, notes=notes, source=mail.subject)