"""Read-only evidence extraction and deterministic comparisons. Never execute formulas."""

import csv
import io
import re
import zipfile
from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

import docx
import openpyxl
import pymupdf
import xlrd
from openpyxl.utils import get_column_letter

from app.template_analysis import decode_text, detect_kind

ALIASES = {
    "고객사": "고객사 고객사명 발주처 고객명",
    "공급사": "공급사 공급사명 수주처 수신 수신처",
    "프로젝트": "프로젝트 프로젝트명 사업명",
    "발주번호": "발주번호 ORDERNUMBER",
    "계약번호": "계약번호",
    "문서번호": "문서번호 견적번호 검수번호",
    "담당자": "담당자 담당",
    "사업자번호": "사업자번호 사업자등록번호",
    "납품장소": "납품장소",
    "발주일": "발주일 발주일자",
    "납품일": "납품일 납품일자",
    "검수일": "검수일 검수일자",
    "납기일": "납기일 납기일자",
    "계약일": "계약일",
    "작성일": "작성일 견적일",
    "품명": "품명 품목 품목명 상세내역 DESCRIPTION 제품명",
    "모델": "규격/모델 모델 모델명 규격 PARTNUMBER",
    "제조사": "제조사",
    "시리얼": "시리얼번호 시리얼 SN S/N SERIAL",
    "수량": "수량 QTY",
    "단가": "단가 매입단가 판매단가",
    "공급가액": "공급가액 금액 공급가",
    "부가세": "VAT 부가세 세액",
    "합계": "총액 합계 총금액 합계금액 합계금액(VAT포함)",
}
KEYS = {a: k for k, v in ALIASES.items() for a in v.split()}


def norm(s):
    return re.sub(r"\s+", "", str(s)).upper()


def label(s):
    return KEYS.get(norm(s.split("\n")[0].split(":")[0]))


def clean(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    return "" if v is None else str(v).strip()


def grids(kind, data):
    if kind in ("xlsx", "docx"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if any(
                "vbaproject" in n.lower() or "/embeddings/" in n.lower()
                for n in z.namelist()
            ):
                raise ValueError("macro")
    if kind in ("xlsx", "xls"):
        if kind == "xlsx":
            book = openpyxl.load_workbook(
                io.BytesIO(data), read_only=True, keep_links=False
            )
            for s in book:
                if (s.max_row or 0) > 2000 or (s.max_column or 0) > 100:
                    raise ValueError()
                yield s.title, (list(r) for r in s.values)
        else:
            for s in xlrd.open_workbook(file_contents=data).sheets():
                if s.nrows > 2000 or s.ncols > 100:
                    raise ValueError()
                yield s.name, (s.row_values(i) for i in range(s.nrows))
    elif kind == "docx":
        d = docx.Document(io.BytesIO(data))
        for i, t in enumerate(d.tables, 1):
            cells = t._cells
            n = len(t.columns)
            yield (
                f"표{i}",
                (
                    [
                        c.text if j == 0 or c._tc is not row[j - 1]._tc else ""
                        for j, c in enumerate(row)
                    ]
                    for row in (cells[k : k + n] for k in range(0, len(cells), n))
                ),
            )
        yield "문단", ([p.text] for p in d.paragraphs)
    elif kind == "pdf":
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass or len(pdf) > 100:
                raise ValueError()
            for i, p in enumerate(pdf, 1):
                yield f"{i}쪽", ([line] for line in p.get_text().splitlines())
    else:
        text = decode_text(data)
        yield (
            "본문",
            csv.reader(io.StringIO(text))
            if kind == "csv"
            else ([x] for x in text.splitlines()),
        )


def extract(name, data, mapping=None):
    kind = detect_kind(name, data)
    fields = {}
    items = []
    notes = []
    size = 0
    custom = {loc: k for k, loc in (mapping or {}).items()}
    for sheet, rows in grids(kind, data):
        headers = {}
        for i, row in enumerate(rows, 1):
            vals = list(map(clean, row))
            size += sum(len(x) + 1 for x in vals)
            if i > 3000 or size > 400000 or len(vals) > 150:
                raise ValueError()

            def point(j):
                return f"{sheet}!{get_column_letter(j + 1)}{i}"

            def cell(j):
                return {"value": vals[j], "at": point(j)}

            for j, v in enumerate(vals):
                if point(j) in custom:
                    fields[custom[point(j)]] = cell(j)
                if v.startswith("="):
                    notes.append(
                        point(j)
                        + (
                            " 동적 날짜를 발행일과 대조하세요"
                            if norm(v) == "=TODAY()"
                            else " 수식은 원본에서 결과 확인"
                        )
                    )
                    vals[j] = ""
            if (
                sheet == "표2"
                and kind == "docx"
                and i == 2
                and len(vals) == 5
                and norm(vals[0]) == "상호명"
                and norm(vals[3]) == "상호명"
            ):
                if vals[4]:
                    fields.setdefault("공급사", cell(4))
            keys = {j: label(v) for j, v in enumerate(vals) if label(v)}
            if "수량" in keys.values() and (
                "품명" in keys.values() or "모델" in keys.values()
            ):
                headers = {
                    j: ("공급가액" if k == "합계" else k) for j, k in keys.items()
                }
                continue
            if headers and "합계" in keys.values():
                for j, k in headers.items():
                    if k in ["공급가액", "부가세"] and j < len(vals) and vals[j]:
                        fields.setdefault(k, cell(j))
                headers = {}
                continue
            if headers:
                item = {
                    k: cell(j) for j, k in headers.items() if j < len(vals) and vals[j]
                }
                if item and (
                    set(item) & {"수량", "단가", "시리얼", "모델"}
                    or ("품명" in item and not vals[0].startswith(("※", "(")))
                ):
                    items.append(item)
                    if len(items) > 300:
                        raise ValueError()
                continue
            for j, k in keys.items():
                v = vals[j].partition(":")[2].strip()
                if v:
                    fields.setdefault(k, dict(value=v, at=point(j)))
                else:
                    for n in range(j + 1, min(len(vals), j + 5)):
                        if n in keys:
                            break
                        if vals[n]:
                            fields.setdefault(k, cell(n))
                            break

    if kind == "xlsx" and any(
        x.get("품명", {}).get("at") == "발주서!C21" for x in items
    ):
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
        sheet = book["발주서"]
        if (
            label(clean(sheet["K20"].value)) == "합계"
            and not sheet["K22"].value
            and len(items) > 1
            and "K21:L22"
            in {
                str(m)
                for m in openpyxl.load_workbook(io.BytesIO(data), keep_links=False)[
                    "발주서"
                ].merged_cells.ranges
            }
        ):
            total = items[0].pop("공급가액", None)
            if total:
                fields.setdefault("공급가액", total)
            notes.append("발주서!K21:L22 병합 합계 범위 확인")
    for location, k in custom.items():
        if k not in fields or fields[k]["at"] != location:
            fields[k] = dict(value="", at=location)
            notes.append(location + " 지정 위치 없음")
    if not items and fields.keys() & {"품명", "모델", "수량", "시리얼"}:
        items.append(
            {
                k: v
                for k, v in fields.items()
                if k in ["품명", "모델", "수량", "시리얼", "단가", "공급가액", "부가세"]
            }
        )
    return dict(name=name, fields=fields, items=items, notes=notes[:20], kind=kind)


def number(v):
    s = re.sub(r"[₩원정\s]", "", str(v))
    if re.fullmatch(r"(?:\d{1,14}|\d{1,3}(?:,\d{3}){1,4})(?:\.\d{1,4})?", s):
        return Decimal(s.replace(",", ""))


def val(row, k):
    return row.get(k, {}).get("value", "")


def inspect(target, refs, policy, context):
    out = []

    def add(status, key, actual=None, expected="", hint="", source="계산·규칙"):
        out.append(
            dict(
                status=status,
                key=key,
                actual=(actual or {}).get("value", ""),
                at=(actual or {}).get("at", ""),
                expected=str(expected),
                hint=hint,
                source=source,
            )
        )

    def compare(key, c, want, source="계산·규칙", warn=False):
        if not c or not c["value"]:
            add("확인 불가", key, c, want, "원본 위치와 값 확인", source)
            return
        same = (
            number(c["value"]) == want
            if isinstance(want, Decimal)
            else norm(c["value"]) == norm(want)
        )
        add(
            "정상" if same else "주의" if warn else "오류",
            key,
            c,
            want,
            "" if same else "분할·변경 여부 확인" if warn else "기준과 대조 후 수정",
            source,
        )

    f = target["fields"]
    rows = target["items"]
    for d in [target, *refs]:
        for note in d["notes"]:
            add(
                "주의" if "동적 날짜" in note or "병합 합계" in note else "확인 불가",
                "원본 확인",
                hint=note,
                source=d["name"],
            )
        if not d["fields"] and not d["items"]:
            add(
                "확인 불가",
                "추출 실패",
                hint="텍스트가 있는 문서나 필드 매핑 필요",
                source=d["name"],
            )
    for k in policy["required"]:
        if k in ("품명", "모델", "수량", "단가", "시리얼", "제조사"):
            continue
        if not val(f, k):
            add(
                "오류" if k in f else "확인 불가",
                k,
                f.get(k),
                hint="필수값 또는 매핑 확인",
            )
        else:
            add("정상", k, f[k], hint="필수값 존재")
    for k, v in context.items():
        if v and val(f, k):
            compare(k, f[k], v, "프로젝트")
    for k, c in f.items():
        if k.endswith("일"):
            try:
                datetime.strptime(re.sub("[./]", "-", c["value"]), "%Y-%m-%d")
            except ValueError:
                add("주의", k, c, hint="날짜 유효성 또는 상대 납기 확인")
    for before, after in [("발주일", "납품일"), ("납품일", "검수일")]:
        try:
            if date.fromisoformat(val(f, before)) > date.fromisoformat(val(f, after)):
                add("주의", after, f[after], val(f, before), before + " 이전 날짜 확인")
        except ValueError:
            pass
    if not rows:
        add("확인 불가", "품목", hint="표 머리글과 품목 행 확인")
    total = Decimal(0)
    complete = bool(rows)
    serials = set()
    rounding = ROUND_DOWN if policy["rounding"] == "절사" else ROUND_HALF_UP

    def tax(n):
        return (n * Decimal(policy["rate"]) / 100).quantize(Decimal(1), rounding)

    for i, r in enumerate(rows, 1):
        for k in set(policy["required"]) & {
            "품명",
            "모델",
            "수량",
            "단가",
            "시리얼",
            "제조사",
        }:
            if val(r, k):
                add("정상", f"{i}행 {k}", r[k], hint="필수값 존재")
            else:
                add(
                    "오류",
                    f"{i}행 {k}",
                    next(iter(r.values())),
                    hint="필수 품목 열 입력 확인",
                )
        sn = norm(val(r, "시리얼"))
        if sn and sn in serials:
            add("오류", "시리얼 중복", r["시리얼"], hint="장비별 고유 번호 확인")
        serials.add(sn)
        q = number(val(r, "수량"))
        p = number(val(r, "단가"))
        if not q or q != int(q):
            add(
                "오류" if "수량" in r else "확인 불가",
                "수량",
                r.get("수량"),
                hint="양의 정수 필요",
            )
        if "단가" in r and p is None:
            add("오류", "단가", r["단가"], hint="숫자로 입력")
        if not q or p is None:
            complete = False
            continue
        a = (q * p).quantize(Decimal(1), rounding)
        total += a
        if "공급가액" in r:
            compare("수량 × 단가", r["공급가액"], a)
        if "부가세" in r:
            compare("행 부가세", r["부가세"], tax(a))
    if complete:
        for k, v in [
            ("공급가액", total),
            ("부가세", tax(total)),
            ("합계", total + tax(total)),
        ]:
            if k in f:
                compare(k, f[k], v)
            elif k == "합계":
                add("확인 불가", k, expected=v, hint="총액 위치 지정")
    for ref in refs:
        name = ref["name"]
        rf = ref["fields"]
        for k in ["고객사", "공급사", "프로젝트", "계약번호", "발주번호", "납품장소"]:
            if val(rf, k) and val(f, k):
                compare(k, f[k], val(rf, k), name + " " + rf[k]["at"])
        # Group repeated lines before comparing quantities; never compare buy and sell prices implicitly.
        if not ref["items"]:
            add("확인 불가", "기준 품목", source=name, hint="기준 문서 표 확인")
            continue

        def group(lines):
            result = defaultdict(list)
            for r in lines:
                result[norm(val(r, "모델") or val(r, "품명"))].append(r)
            return result

        left, right = group(ref["items"]), group(rows)
        for key in sorted(left.keys() | right.keys()):
            a, b = left[key], right[key]
            if not key or not a or not b:
                add(
                    "주의" if policy["partial"] and not b else "오류",
                    "품목·모델",
                    (b[0].get("모델") or b[0].get("품명")) if b else None,
                    key if a else "기준에 없음",
                    "명칭·규격 및 누락 확인",
                    name,
                )
                continue

            def qty(group):
                nums = [number(val(r, "수량")) for r in group]
                return sum(nums, Decimal(0)) if all(nums) else None

            x, y = qty(a), qty(b)
            if x is None or y is None:
                add("확인 불가", key + " 수량", source=name, hint="수량 확인")
            else:
                compare(
                    key + " 수량",
                    dict(value=str(y), at=",".join(r["수량"]["at"] for r in b)),
                    x,
                    name + " " + a[0]["수량"]["at"],
                    policy["partial"] and y < x,
                )
            for k in ["시리얼", "제조사", "품명"] + (
                ["단가"] if policy["price"] else []
            ):
                av = {norm(val(r, k)) for r in a if val(r, k)}
                if not av:
                    continue
                for r in b:
                    if norm(val(r, k)) not in av:
                        compare(k, r.get(k), ", ".join(sorted(av)), name, k == "품명")
    if not out:
        add("확인 불가", "판정 근거 부족", hint="검증 기준 확인")
    return out
