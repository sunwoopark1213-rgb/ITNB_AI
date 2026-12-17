import csv
import io
import re
import zipfile
from pathlib import Path

import pymupdf
import xlrd
from docx import Document
from openpyxl import load_workbook

MAX_SIZE = 10 * 1024 * 1024
EXTENSIONS = {
    ".xlsx": "xlsx", ".xls": "xls", ".docx": "docx",
    ".pdf": "pdf", ".csv": "csv", ".txt": "txt",
}
KEYWORDS = (
    "일자", "날짜", "작성일", "고객사", "공급자", "공급받는", "사업자등록번호",
    "품명", "규격", "수량", "단가", "금액", "공급가액", "부가세", "세액", "합계",
    "비고", "성명", "담당자", "서명", "결재", "승인", "확인", "납기", "장소",
    "사유", "기간",
)
NOTICE = "항목은 키워드 규칙으로 찾은 후보입니다. 필수 항목은 직접 확인하세요."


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


def is_label(value) -> bool:
    text = str(value).strip()
    return 0 < len(text) <= 40 and any(word in text for word in KEYWORDS)


def label(where: str, text) -> dict:
    return {"where": where, "text": str(text).strip()}


def analyze_xlsx(data: bytes) -> dict:
    book = load_workbook(io.BytesIO(data))  # 수식은 계산하지 않음
    sheets, labels = [], []
    for sheet in book.worksheets:
        formulas = 0
        for row in sheet.iter_rows(
            min_row=1,
            max_row=min(sheet.max_row, 200),
            max_col=min(sheet.max_column, 50),
        ):
            for cell in row:
                if not isinstance(cell.value, str):
                    continue
                if cell.value.startswith("="):
                    formulas += 1
                elif is_label(cell.value) and len(labels) < 100:
                    labels.append(label(f"{sheet.title}!{cell.coordinate}", cell.value))
        sheets.append(
            {
                "name": sheet.title,
                "rows": sheet.max_row,
                "columns": sheet.max_column,
                "merged": len(sheet.merged_cells.ranges),
                "formulas": formulas,
                "print_area": sheet.print_area,
                "orientation": sheet.page_setup.orientation,
            }
        )
    return {"sheets": sheets, "labels": labels}


def analyze_xls(data: bytes) -> dict:
    book = xlrd.open_workbook(file_contents=data)
    sheets, labels = [], []
    for sheet in book.sheets():
        sheets.append({"name": sheet.name, "rows": sheet.nrows, "columns": sheet.ncols})
        for row in range(min(sheet.nrows, 200)):
            for column in range(min(sheet.ncols, 50)):
                value = sheet.cell_value(row, column)
                if isinstance(value, str) and is_label(value) and len(labels) < 100:
                    labels.append(label(f"{sheet.name}!R{row + 1}C{column + 1}", value))
    return {"sheets": sheets, "labels": labels}


def analyze_docx(data: bytes) -> dict:
    document = Document(io.BytesIO(data))
    texts = [paragraph.text for paragraph in document.paragraphs]
    tables = []
    for table in document.tables[:30]:
        tables.append({"rows": len(table.rows), "columns": len(table.columns)})
        for row in table.rows[:50]:
            texts.extend(cell.text for cell in row.cells)
    placeholders = sorted(
        set(re.findall(r"\{\{\s*([^{}]{1,40}?)\s*\}\}", "\n".join(texts)))
    )
    labels = [label("본문", text) for text in dict.fromkeys(texts) if is_label(text)]
    return {
        "paragraphs": len(document.paragraphs),
        "tables": tables,
        "placeholders": placeholders,
        "labels": labels[:100],
    }


def analyze_pdf(data: bytes) -> dict:
    document = pymupdf.open(stream=data, filetype="pdf")
    try:
        text = "\n".join(page.get_text() for page in list(document)[:3])
        fields = sum(
            1 for page in list(document)[:20] for _ in (page.widgets() or [])
        )
        result = {
            "pages": document.page_count,
            "form_fields": fields,
            "labels": [
                label("앞 3쪽", line) for line in dict.fromkeys(text.splitlines())
                if is_label(line)
            ][:100],
        }
        if not text.strip():
            result["warnings"] = ["텍스트가 없는 PDF입니다. OCR이 필요할 수 있습니다."]
        return result
    finally:
        document.close()


def analyze_text(kind: str, data: bytes) -> dict:
    lines = decode_text(data).splitlines()
    if kind == "csv" and lines:
        header = [cell.strip() for cell in next(csv.reader([lines[0]])) if cell.strip()]
        return {"lines": len(lines), "labels": [label("첫 줄", c) for c in header[:100]]}
    labels = [label(f"{n}행", line) for n, line in enumerate(lines[:200], 1) if is_label(line)]
    return {"lines": len(lines), "labels": labels[:100]}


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
    except Exception:
        return {
            "kind": kind, "status": "failed", "labels": [],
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