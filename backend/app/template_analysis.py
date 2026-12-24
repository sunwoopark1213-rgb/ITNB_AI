import csv
import io
import re
import zipfile
from pathlib import Path

import pymupdf
import xlrd
from docx import Document
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

MAX_SIZE = 10 * 1024 * 1024
MAX_ROWS, MAX_COLS = 200, 50
EXTENSIONS = {
    ".xlsx": "xlsx", ".xls": "xls", ".docx": "docx",
    ".pdf": "pdf", ".csv": "csv", ".txt": "txt",
}
KEYWORDS = (
    "일자", "날짜", "작성일", "수신", "발신", "참조", "부서", "담당", "전화", "연락처",
    "팩스", "이메일", "E-MAIL", "주소", "상호", "업체", "회사", "고객", "공급", "발주",
    "견적", "납품", "납기", "장소", "결제", "조건", "사업자", "품명", "모델", "번호",
    "NO", "상세", "내역", "규격", "수량", "QTY", "Q'TY", "단가", "금액", "부가세",
    "세액", "합계", "총액", "비고", "특기", "성명", "서명", "결재", "승인", "확인",
    "사유", "기간", "제목", "프로젝트", "계약",
)
ITEM_HEADERS = (
    "NO", "품명", "모델", "상세", "내역", "규격", "수량", "QTY", "Q'TY",
    "단가", "금액", "합계", "비고", "번호",
)
ITEM_PREFIX = "품목."
PLACEHOLDER = r"\{\{\s*([^{}]{1,40}?)\s*\}\}"
NOTICE = "항목은 규칙으로 찾은 후보입니다. 빠진 항목은 '모든 글자 칸'에서 추가하고, 필수 항목은 직접 확인하세요."


class InvalidFile(ValueError):
    pass


def check_zip(data: bytes, required: str):
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise InvalidFile("파일 내용이 형식과 다릅니다.")
    infos = archive.infolist()
    if len(infos) > 5000 or sum(info.file_size for info in infos) > 200 * 1024 * 1024:
        raise InvalidFile("파일 구조가 비정상적으로 큽니다.")
    if any("vbaproject" in x.filename.lower() or "/embeddings/" in x.filename.lower() for x in infos):
        raise InvalidFile("매크로 및 내장 파일은 허용하지 않습니다.")
    if required not in archive.namelist():
        raise InvalidFile("파일 내용이 형식과 다릅니다.")


def decode_text(data: bytes) -> str:
    if b"\x00" in data:
        raise InvalidFile("텍스트 파일이 아닙니다.")
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise InvalidFile("글자 인코딩을 읽을 수 없습니다.")


def detect_kind(filename: str, data: bytes) -> str:
    kind = EXTENSIONS.get(Path(filename).suffix.lower())
    if kind is None:
        raise InvalidFile("허용되지 않는 파일 형식입니다.")
    if not data:
        raise InvalidFile("빈 파일입니다.")
    if kind == "pdf" and not data.startswith(b"%PDF-"):
        raise InvalidFile("파일 내용이 형식과 다릅니다.")
    elif kind == "xls" and not data.startswith(bytes.fromhex("D0CF11E0A1B11AE1")):
        raise InvalidFile("파일 내용이 형식과 다릅니다.")
    elif kind == "xlsx":
        check_zip(data, "xl/workbook.xml")
    elif kind == "docx":
        check_zip(data, "word/document.xml")
    elif kind in ("csv", "txt"):
        decode_text(data)
    return kind


def clean_text(value) -> str:
    """공백·줄바꿈을 정리하고, '공 급 가 액'처럼 한 글자씩 띄운 글자는 붙임"""
    tokens = str(value).split()
    if len(tokens) > 1 and all(len(token) == 1 for token in tokens):
        return "".join(tokens)
    return " ".join(tokens)


def norm(text) -> str:
    return re.sub(r"\s+", "", str(text)).upper().strip(":：")


def has_keyword(text, words) -> bool:
    normalized = norm(text)
    return any(word in normalized for word in words)


def is_number_text(text: str) -> bool:
    return re.fullmatch(r"[\d,.\-\s%원]+", text) is not None


def scan_grid(name, grid, merged):
    """칸 격자에서 항목 후보, 모든 글자 칸, 품목표를 찾음"""

    def span(row, column):
        for r1, c1, r2, c2 in merged:
            if r1 <= row <= r2 and c1 <= column <= c2:
                return r1, c1, r2, c2
        return row, column, row, column

    def is_empty(row, column):
        row, column, _, _ = span(row, column)
        value = grid.get((row, column))
        return value is None or (isinstance(value, str) and not value.strip())

    def address(row, column):
        row, column, _, _ = span(row, column)
        return f"{name}!{get_column_letter(column)}{row}"

    texts = {
        key: clean_text(value)
        for key, value in grid.items()
        if isinstance(value, str)
        and value.strip()
        and not value.startswith("=")
        and "{{" not in value
    }

    tables, header_rows = [], set()
    last_row = max((row for row, _ in grid), default=0)
    for row in sorted({row for row, _ in texts}):
        header = sorted(
            (column, text)
            for (r, column), text in texts.items()
            if r == row and has_keyword(text, ITEM_HEADERS)
        )
        if len(header) < 3:
            continue
        data_rows = 0
        for below in range(row + 1, min(row + 101, last_row + 1)):
            if any(not is_empty(below, column) for column, _ in header):
                break
            data_rows += 1
        header_rows.add(row)
        tables.append(
            {
                "sheet": name,
                "header_row": row,
                "columns": [
                    {"text": text, "cell": f"{get_column_letter(column)}{row}"}
                    for column, text in header
                ],
                "data_rows": data_rows,
            }
        )

    labels, cells = [], []
    for (row, column), text in sorted(texts.items()):
        if len(text) > 40 or is_number_text(text):
            continue
        r1, c1, r2, c2 = span(row, column)
        right_empty = is_empty(r1, c2 + 1)
        value_at = None
        if right_empty:
            value_at = address(r1, c2 + 1)
        elif is_empty(r2 + 1, c1):
            value_at = address(r2 + 1, c1)
        where = address(row, column)
        if len(cells) < 400:
            cells.append({"where": where, "text": text, "value_at": value_at})
        if row in header_rows or len(labels) >= 150:
            continue
        slot = right_empty and len(norm(text)) <= 12
        if has_keyword(text, KEYWORDS) or text.endswith((":", "：")) or slot:
            labels.append(
                {"where": where, "text": text.rstrip(":：").strip(), "value_at": value_at}
            )
    return labels, cells, tables


def sheet_info(name, rows, columns, grid, tables):
    formulas = sum(1 for v in grid.values() if isinstance(v, str) and v.startswith("="))
    return {
        "name": name, "rows": rows, "columns": columns,
        "formulas": formulas, "item_tables": len(tables),
    }


def find_placeholders(sheet_name, grid, max_row):
    scalars, rows = [], {}
    for (row, column), value in sorted(grid.items()):
        if not isinstance(value, str) or "{{" not in value:
            continue
        cell = f"{get_column_letter(column)}{row}"
        for found in re.findall(PLACEHOLDER, value):
            name = found.strip()
            if name.startswith(ITEM_PREFIX):
                rows.setdefault(row, []).append(
                    {"name": name[len(ITEM_PREFIX):].strip(), "cell": cell, "column": column}
                )
            else:
                scalars.append({"name": name, "cell": f"{sheet_name}!{cell}", "text": value})

    tables = []
    for row, columns in rows.items():
        first = min(c["column"] for c in columns)
        last = max(c["column"] for c in columns)
        capacity = 1
        for below in range(row + 1, min(row + 101, max_row + 1)):
            if any(
                grid.get((below, column)) not in (None, "")
                for column in range(first, last + 1)
            ):
                break
            capacity += 1
        tables.append(
            {"sheet": sheet_name, "row": row, "columns": columns, "capacity": capacity}
        )
    return scalars, tables


def analyze_xlsx(data: bytes) -> dict:
    book = load_workbook(io.BytesIO(data))  # 수식은 계산하지 않음
    sheets, labels, cells, tables = [], [], [], []
    placeholders, item_placeholders, placeholder_labels = [], [], []
    for sheet in book.worksheets:
        grid = {}
        for row in sheet.iter_rows(
            min_row=1,
            max_row=min(sheet.max_row, MAX_ROWS),
            max_col=min(sheet.max_column, MAX_COLS),
        ):
            for cell in row:
                if cell.value is not None:
                    grid[(cell.row, cell.column)] = cell.value
        merged = [
            (m.min_row, m.min_col, m.max_row, m.max_col)
            for m in sheet.merged_cells.ranges
        ]
        found_labels, found_cells, found_tables = scan_grid(sheet.title, grid, merged)
        scalars, item_tables = find_placeholders(sheet.title, grid, sheet.max_row)
        info = sheet_info(sheet.title, sheet.max_row, sheet.max_column, grid, found_tables)
        info.update(
            merged=len(merged),
            print_area=sheet.print_area,
            orientation=sheet.page_setup.orientation,
        )
        sheets.append(info)
        labels += found_labels
        cells += found_cells
        tables += found_tables
        placeholders += scalars
        item_placeholders += item_tables
        placeholder_labels += [
            {"where": p["cell"], "text": p["name"], "value_at": p["cell"]}
            for p in scalars
        ]
    result = {
        "sheets": sheets,
        "labels": (placeholder_labels + labels)[:150],
        "cells": cells[:400],
        "item_tables": tables,
        "placeholders": sorted({p["name"] for p in placeholders}),
        "cell_placeholders": placeholders,
        "item_placeholders": item_placeholders,
    }
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    if any(n.startswith("xl/drawings/") for n in names):
        result["warnings"] = [
            "도형·텍스트 상자 안의 글자는 읽지 못합니다. 칸이 아닌 도형에 적힌 항목은 목록에 나오지 않습니다."
        ]
    return result


def analyze_xls(data: bytes) -> dict:
    book = xlrd.open_workbook(file_contents=data)
    sheets, labels, cells, tables = [], [], [], []
    for sheet in book.sheets():
        grid = {}
        for row in range(min(sheet.nrows, MAX_ROWS)):
            for column in range(min(sheet.ncols, MAX_COLS)):
                value = sheet.cell_value(row, column)
                if value != "":
                    grid[(row + 1, column + 1)] = value
        found_labels, found_cells, found_tables = scan_grid(sheet.name, grid, [])
        sheets.append(sheet_info(sheet.name, sheet.nrows, sheet.ncols, grid, found_tables))
        labels += found_labels
        cells += found_cells
        tables += found_tables
    return {
        "sheets": sheets,
        "labels": labels[:150],
        "cells": cells[:400],
        "item_tables": tables,
    }


def entries_to_result(entries):
    labels, cells, seen = [], [], set()
    for where, raw in entries:
        text = clean_text(raw)
        if not text or text in seen or len(text) > 40 or is_number_text(text):
            continue
        seen.add(text)
        cells.append({"where": where, "text": text, "value_at": None})
        if has_keyword(text, KEYWORDS) and len(labels) < 150:
            labels.append(
                {"where": where, "text": text.rstrip(":：").strip(), "value_at": None}
            )
    return {"labels": labels, "cells": cells[:400]}


def analyze_docx(data: bytes) -> dict:
    document = Document(io.BytesIO(data))
    entries = [("본문", paragraph.text) for paragraph in document.paragraphs]
    tables = []
    for number, table in enumerate(document.tables[:30], start=1):
        tables.append({"rows": len(table.rows), "columns": len(table.columns)})
        for row in table.rows[:50]:
            for cell in row.cells:
                entries.append((f"표{number}", cell.text))
    all_text = "\n".join(text for _, text in entries)
    return {
        "paragraphs": len(document.paragraphs),
        "tables": tables,
        "placeholders": sorted(set(re.findall(PLACEHOLDER, all_text))),
        **entries_to_result(entries),
    }


def analyze_pdf(data: bytes) -> dict:
    document = pymupdf.open(stream=data, filetype="pdf")
    try:
        text = "\n".join(page.get_text() for page in list(document)[:3])
        fields = sum(1 for page in list(document)[:20] for _ in (page.widgets() or []))
        result = {
            "pages": document.page_count,
            "form_fields": fields,
            **entries_to_result(("앞 3쪽", line) for line in text.splitlines()),
        }
        if not text.strip():
            result["warnings"] = ["텍스트가 없는 PDF입니다. OCR이 필요할 수 있습니다."]
        return result
    finally:
        document.close()


def analyze_text(kind: str, data: bytes) -> dict:
    lines = decode_text(data).splitlines()
    if kind == "csv" and lines:
        header = [cell for cell in next(csv.reader([lines[0]])) if cell.strip()]
        entries = [("첫 줄", cell) for cell in header]
        result = entries_to_result(entries)
        result["labels"] = result["cells"][:100]
        return {"lines": len(lines), **result}
    entries = [(f"{n}행", line) for n, line in enumerate(lines[:200], 1)]
    return {"lines": len(lines), **entries_to_result(entries)}


def analyze(kind: str, data: bytes) -> dict:
    try:
        if kind == "xlsx":
            body = analyze_xlsx(data)
        elif kind == "xls":
            body = analyze_xls(data)
        elif kind == "docx":
            body = analyze_docx(data)
        elif kind == "pdf":
            body = analyze_pdf(data)
        else:
            body = analyze_text(kind, data)
    except Exception as error:
        return {
            "kind": kind,
            "status": "failed",
            "error": type(error).__name__,
            "labels": [],
            "warnings": ["자동 분석에 실패했습니다. 항목을 직접 확인하세요."],
        }
    warnings = [NOTICE, *body.pop("warnings", [])]
    return {"kind": kind, "status": "ok", "warnings": warnings, **body}


def summarize_changes(old: dict, new: dict) -> list:
    changes = []
    if old.get("kind") != new.get("kind"):
        changes.append(f"파일 형식 변경: {old.get('kind')} → {new.get('kind')}")
    old_sheets = {s["name"] for s in old.get("sheets", [])}
    new_sheets = {s["name"] for s in new.get("sheets", [])}
    if old_sheets != new_sheets:
        changes.append(f"시트 변경: {sorted(old_sheets)} → {sorted(new_sheets)}")
    old_labels = {item["text"] for item in old.get("labels", [])}
    new_labels = {item["text"] for item in new.get("labels", [])}
    if new_labels - old_labels:
        changes.append("추가된 항목 후보: " + ", ".join(sorted(new_labels - old_labels)[:20]))
    if old_labels - new_labels:
        changes.append("사라진 항목 후보: " + ", ".join(sorted(old_labels - new_labels)[:20]))
    return changes or ["항목 후보에 변화가 없습니다."]