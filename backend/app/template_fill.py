import io
import re
import zipfile

from docx import Document
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]{1,40}?)\s*\}\}")
SUPPORTED = ("xlsx", "docx")
NUMBER_ROLES = ("supply", "vat", "total")


def issue(level, message):
    return {"level": level, "message": message}


def parse_number(text):
    cleaned = re.sub(r"[,\s원]", "", text)
    return int(cleaned) if re.fullmatch(r"-?\d{1,15}", cleaned) else None


def iter_paragraphs(container):
    yield from container.paragraphs
    for table in container.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from iter_paragraphs(cell)


def top_left(sheet, cell):
    if isinstance(cell, MergedCell):
        for merged in sheet.merged_cells.ranges:
            if cell.coordinate in merged:
                return sheet.cell(merged.min_row, merged.min_col)
    return cell


def right_of(sheet, cell):
    column = cell.column
    for merged in sheet.merged_cells.ranges:
        if cell.coordinate in merged:
            column = merged.max_col
            break
    return top_left(sheet, sheet.cell(cell.row, column + 1))


def apply_amounts(fields, values, tax_type, issues):
    """금액은 코드로 계산하고, 입력값이 계산값과 다르면 오류로 표시"""
    roles = {f["role"]: f["label"] for f in fields if f.get("role")}
    computed = set()
    if "supply" not in roles:
        return computed
    supply = parse_number(values.get(roles["supply"], ""))
    if supply is None:
        return computed
    vat = supply // 10 if tax_type == "taxable" else 0
    for role, amount in (("vat", vat), ("total", supply + vat)):
        label = roles.get(role)
        if not label:
            continue
        given = values.get(label, "")
        if given and parse_number(given) != amount:
            issues.append(issue("error", f"{label}은(는) {amount:,}원이어야 합니다."))
        values[label] = str(amount)
        computed.add(label)
    return computed


def resolve_xlsx(book, field, where):
    label = field["label"]
    try:
        if field.get("target"):
            sheet_name, coordinate = field["target"].rsplit("!", 1)
            sheet = book[sheet_name]
            cell = top_left(sheet, sheet[coordinate.strip().upper()])
            source = "confirmed"
        elif label in where:
            sheet_name, coordinate = where[label].rsplit("!", 1)
            sheet = book[sheet_name]
            cell = right_of(sheet, sheet[coordinate])
            source = "suggested"
        else:
            return None, None, ("error", f"{label}: 작성 위치를 알 수 없습니다. 위치를 지정하세요.")
    except Exception:
        return None, None, ("error", f"{label}: 작성 위치를 찾을 수 없습니다.")
    if isinstance(cell.value, str) and cell.value.startswith("="):
        return None, None, ("error", f"{label}: 수식이 있는 칸은 덮어쓸 수 없습니다.")
    target = f"{sheet_name}!{cell.coordinate}"
    problem = None
    if cell.value not in (None, ""):
        problem = ("warning", f"{label}: {target}의 기존 값을 덮어씁니다.")
    return target, source, problem


def build_plan(kind, data, analysis, fields, values, tax_type):
    if kind not in SUPPORTED:
        message = "이 형식은 자동 작성을 지원하지 않습니다. (XLSX, DOCX만 지원)"
        return [], [issue("error", message)]

    issues, rows, used = [], [], set()
    values = {key: value.strip() for key, value in values.items()}
    known = {f["label"] for f in fields}
    for extra in sorted(set(values) - known):
        issues.append(issue("warning", f"양식 항목에 없는 입력은 무시합니다: {extra}"))
    computed = apply_amounts(fields, values, tax_type, issues)

    book = load_workbook(io.BytesIO(data)) if kind == "xlsx" else None
    where = {}
    for item in reversed(analysis.get("labels", [])):
        where[item["text"]] = item["where"]
    placeholders = set(analysis.get("placeholders", []))

    for field in fields:
        label = field["label"]
        value = values.get(label, "")
        if not value:
            if field.get("required"):
                issues.append(issue("error", f"필수 항목 누락: {label}"))
            continue
        raw = value
        if field.get("type") == "number" or field.get("role") in NUMBER_ROLES:
            raw = parse_number(value)
            if raw is None:
                issues.append(issue("error", f"{label}: 숫자만 입력하세요."))
                continue

        if kind == "xlsx":
            target, source, problem = resolve_xlsx(book, field, where)
        elif label in placeholders:
            target, source, problem = "{{" + label + "}}", "confirmed", None
        else:
            target, source = None, None
            problem = ("error", f"{label}: 양식에 {{{{{label}}}}} 표시가 없습니다.")
        if problem:
            issues.append(issue(*problem))
        if target is None:
            continue
        if target in used:
            issues.append(issue("error", f"{label}: 다른 항목과 같은 칸입니다. ({target})"))
            continue
        used.add(target)
        rows.append(
            {
                "label": label,
                "target": target,
                "source": source,
                "value": f"{raw:,}" if isinstance(raw, int) else raw,
                "raw": raw,
                "computed": label in computed,
            }
        )
    return rows, issues


def package_warnings(kind, data):
    warnings = []
    if kind == "xlsx":
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        if any(n.startswith(("xl/drawings/", "xl/charts/", "xl/media/")) for n in names):
            warnings.append(
                issue("warning", "원본에 그림·도형·차트가 있어 저장하면 사라질 수 있습니다.")
            )
    elif kind == "docx":
        document = Document(io.BytesIO(data))
        for section in document.sections:
            parts = (section.header, section.footer)
            if any("{{" in p.text for part in parts for p in part.paragraphs):
                warnings.append(
                    issue("warning", "머리글·바닥글의 {{ }} 표시는 채워지지 않습니다.")
                )
                break
    return warnings


def fill_xlsx(data, rows):
    book = load_workbook(io.BytesIO(data))
    for row in rows:
        sheet_name, coordinate = row["target"].rsplit("!", 1)
        cell = book[sheet_name][coordinate]
        cell.value = row["raw"]
        if isinstance(row["raw"], str):
            cell.data_type = "s"  # 입력값이 수식으로 실행되지 않게 함
        elif cell.number_format == "General":
            cell.number_format = "#,##0"
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def replace_text(text, mapping):
    return PLACEHOLDER.sub(lambda m: mapping.get(m.group(1).strip(), m.group(0)), text)


def fill_docx(data, rows):
    mapping = {row["label"]: row["value"] for row in rows}
    document = Document(io.BytesIO(data))
    for paragraph in iter_paragraphs(document):
        text = paragraph.text
        if "{{" not in text:
            continue
        new_text = replace_text(text, mapping)
        if new_text == text:
            continue
        for run in paragraph.runs:  # 서식을 유지하며 같은 서식 안의 표시를 교체
            run.text = replace_text(run.text, mapping)
        if paragraph.text != new_text and paragraph.runs:
            runs = paragraph.runs  # 여러 서식에 걸친 표시는 첫 서식으로 합침
            runs[0].text = new_text
            for run in runs[1:]:
                run.text = ""
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def fill(kind, data, rows):
    return fill_xlsx(data, rows) if kind == "xlsx" else fill_docx(data, rows)


def verify(kind, output, rows):
    """저장된 파일을 다시 열어 입력값이 들어갔는지 확인"""
    issues = []
    if kind == "xlsx":
        book = load_workbook(io.BytesIO(output))
        for row in rows:
            sheet_name, coordinate = row["target"].rsplit("!", 1)
            value = book[sheet_name][coordinate].value
            expected = row["raw"]
            same = value == expected if isinstance(expected, int) else str(value) == expected
            if not same:
                issues.append(issue("error", f"{row['label']}: 저장된 값이 입력과 다릅니다."))
    else:
        document = Document(io.BytesIO(output))
        text = "\n".join(p.text for p in iter_paragraphs(document))
        remaining = {name.strip() for name in PLACEHOLDER.findall(text)}
        for row in rows:
            if row["value"] not in text or row["label"] in remaining:
                issues.append(issue("error", f"{row['label']}: 저장된 문서에서 확인되지 않습니다."))
    return issues