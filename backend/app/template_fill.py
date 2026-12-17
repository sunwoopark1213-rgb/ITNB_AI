import io
import re
import zipfile

from docx import Document
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.utils import get_column_letter

from app.template_analysis import has_keyword, norm

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]{1,40}?)\s*\}\}")
SUPPORTED = ("xlsx", "docx")
NUMBER_ROLES = ("supply", "vat", "total")
QTY_WORDS = ("수량", "QTY", "Q'TY")
PRICE_WORDS = ("단가",)
AMOUNT_WORDS = ("금액", "합계")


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


def row_entry(label, target, source, raw, computed):
    return {
        "label": label,
        "target": target,
        "source": source,
        "value": f"{raw:,}" if isinstance(raw, int) else raw,
        "raw": raw,
        "computed": computed,
    }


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


def plan_items(analysis, items, issues):
    """품목표({{품목.열이름}})에 들어갈 줄을 계산. (줄 목록, 금액 합계 또는 None)"""
    tables = analysis.get("item_placeholders") or []
    typed = [
        {key.strip(): str(value).strip() for key, value in item.items()}
        for item in items
    ]
    typed = [item for item in typed if any(item.values())]
    if not tables:
        if typed:
            issues.append(
                issue("warning", "이 양식에는 {{품목.열이름}} 표시가 없어 입력한 품목은 반영되지 않습니다.")
            )
        return [], None
    if len(tables) > 1:
        issues.append(issue("warning", "품목표가 여러 개입니다. 첫 번째 품목표만 채웁니다."))
    table = tables[0]
    if not typed:
        issues.append(issue("error", "품목표가 있는 양식입니다. 품목을 한 줄 이상 입력하세요."))
        return [], None
    if len(typed) > table["capacity"]:
        issues.append(
            issue(
                "error",
                f"품목 {len(typed)}줄을 넣을 수 없습니다. 양식에는 {table['capacity']}줄만 있습니다.",
            )
        )
        return [], None

    columns = table["columns"]
    names = [column["name"] for column in columns]
    qty = next((n for n in names if has_keyword(n, QTY_WORDS)), None)
    price = next((n for n in names if has_keyword(n, PRICE_WORDS)), None)
    amount = next((n for n in names if has_keyword(n, AMOUNT_WORDS)), None)

    rows, total, complete = [], 0, amount is not None
    for number, item in enumerate(typed, start=1):
        label = f"품목 {number}"
        quantity = unit_price = None
        if qty:
            quantity = parse_number(item.get(qty, ""))
            if quantity is None:
                issues.append(issue("error", f"{label}: {qty}을(를) 숫자로 입력하세요."))
        if price:
            unit_price = parse_number(item.get(price, ""))
            if unit_price is None:
                issues.append(issue("error", f"{label}: {price}을(를) 숫자로 입력하세요."))
        row_amount = (
            quantity * unit_price
            if quantity is not None and unit_price is not None
            else None
        )

        cells = []
        for column in columns:
            name = column["name"]
            computed = False
            if norm(name) == "NO":
                raw, computed = number, True
            elif name == qty:
                raw = quantity
            elif name == price:
                raw = unit_price
            elif name == amount:
                given = item.get(name, "")
                if given:
                    raw = parse_number(given)
                    if raw is None:
                        issues.append(issue("error", f"{label}: {name}을(를) 숫자로 입력하세요."))
                    elif row_amount is not None and raw != row_amount:
                        issues.append(
                            issue("error", f"{label}: {name}은(는) {row_amount:,}원이어야 합니다.")
                        )
                else:
                    raw, computed = row_amount, True
            else:
                raw = item.get(name, "")
            if raw in (None, ""):
                continue
            row_number = table["row"] + number - 1
            cells.append(
                {
                    "column": name,
                    "target": f"{table['sheet']}!{get_column_letter(column['column'])}{row_number}",
                    "raw": raw,
                    "value": f"{raw:,}" if isinstance(raw, int) else raw,
                    "computed": computed,
                }
            )
        if amount:
            final = next((c["raw"] for c in cells if c["column"] == amount), None)
            if isinstance(final, int):
                total += final
            else:
                complete = False
        rows.append({"cells": cells})
    return rows, (total if complete else None)


def build_plan(kind, data, analysis, fields, values, items, tax_type):
    if kind not in SUPPORTED:
        message = "이 형식은 자동 작성을 지원하지 않습니다. (XLSX, DOCX만 지원)"
        return [], [issue("error", message)], []

    issues, rows = [], []
    values = {key: value.strip() for key, value in values.items()}
    known = {f["label"] for f in fields}
    for extra in sorted(set(values) - known):
        issues.append(issue("warning", f"양식 항목에 없는 입력은 무시합니다: {extra}"))

    item_rows, items_total = [], None
    if kind == "xlsx":
        item_rows, items_total = plan_items(analysis, items, issues)
    elif any(any(str(v).strip() for v in item.values()) for item in items):
        issues.append(issue("warning", "DOCX 양식은 품목표 자동 입력을 지원하지 않아 품목은 반영되지 않습니다."))
    used = {cell["target"] for row in item_rows for cell in row["cells"]}

    auto = set()
    supply_label = next((f["label"] for f in fields if f.get("role") == "supply"), None)
    if supply_label and not values.get(supply_label) and items_total is not None:
        values[supply_label] = str(items_total)
        auto.add(supply_label)
    computed = apply_amounts(fields, values, tax_type, issues) | auto

    cell_map = {}
    for item in analysis.get("cell_placeholders", []):
        cell_map.setdefault(item["name"], []).append(item["cell"])
    if kind == "xlsx":
        for name in sorted(set(cell_map) - known):
            issues.append(
                issue("warning", f"양식의 {{{{{name}}}}} 표시에 해당하는 항목이 확인·저장되지 않아 비워 둡니다.")
            )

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

        if kind == "xlsx" and label in cell_map:
            for cell in cell_map[label]:
                rows.append(row_entry(label, cell, "placeholder", raw, label in computed))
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
        rows.append(row_entry(label, target, source, raw, label in computed))
    return rows, issues, item_rows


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


def write_cell(book, target, raw):
    sheet_name, coordinate = target.rsplit("!", 1)
    sheet = book[sheet_name]
    cell = top_left(sheet, sheet[coordinate])
    cell.value = raw
    if isinstance(raw, str):
        cell.data_type = "s"  # 입력값이 수식으로 실행되지 않게 함
    elif cell.number_format == "General":
        cell.number_format = "#,##0"


def fill_xlsx(data, rows, item_rows, analysis):
    book = load_workbook(io.BytesIO(data))
    marked = [row for row in rows if row["source"] == "placeholder"]
    raws = {row["label"]: row["raw"] for row in marked}
    shown = {row["label"]: row["value"] for row in marked}

    # {{항목}} 칸: 값이 있으면 채우고, 없으면 표시를 지움
    texts = {}
    for item in analysis.get("cell_placeholders", []):
        texts[item["cell"]] = item["text"]
    for target, text in texts.items():
        sheet_name, coordinate = target.rsplit("!", 1)
        cell = book[sheet_name][coordinate]
        match = PLACEHOLDER.fullmatch(text.strip())
        if match and isinstance(raws.get(match.group(1).strip()), int):
            write_cell(book, target, raws[match.group(1).strip()])
            continue
        new = PLACEHOLDER.sub(lambda m: shown.get(m.group(1).strip(), ""), text).strip()
        cell.value = new or None
        if new:
            cell.data_type = "s"

    # 품목표: 첫 줄의 표시를 지우고 입력한 줄을 채움
    for table in (analysis.get("item_placeholders") or [])[:1]:
        sheet = book[table["sheet"]]
        for column in table["columns"]:
            top_left(sheet, sheet.cell(table["row"], column["column"])).value = None
    for item in item_rows:
        for cell in item["cells"]:
            write_cell(book, cell["target"], cell["raw"])

    for row in rows:
        if row["source"] != "placeholder":
            write_cell(book, row["target"], row["raw"])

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


def fill(kind, data, rows, item_rows, analysis):
    if kind == "xlsx":
        return fill_xlsx(data, rows, item_rows, analysis)
    return fill_docx(data, rows)


def verify(kind, output, rows, item_rows):
    """저장된 파일을 다시 열어 입력값이 들어갔는지 확인"""
    issues = []
    if kind == "xlsx":
        book = load_workbook(io.BytesIO(output))

        def value_at(target):
            sheet_name, coordinate = target.rsplit("!", 1)
            return book[sheet_name][coordinate].value

        for row in rows:
            value, expected = value_at(row["target"]), row["raw"]
            if row["source"] == "placeholder":
                same = value == expected or row["value"] in str(value if value is not None else "")
            else:
                same = value == expected if isinstance(expected, int) else str(value) == expected
            if not same:
                issues.append(issue("error", f"{row['label']}: 저장된 값이 입력과 다릅니다."))
        for number, item in enumerate(item_rows, start=1):
            for cell in item["cells"]:
                value, expected = value_at(cell["target"]), cell["raw"]
                same = value == expected if isinstance(expected, int) else str(value) == expected
                if not same:
                    issues.append(
                        issue("error", f"품목 {number}: {cell['column']} 값이 저장된 파일과 다릅니다.")
                    )
    else:
        document = Document(io.BytesIO(output))
        text = "\n".join(p.text for p in iter_paragraphs(document))
        remaining = {name.strip() for name in PLACEHOLDER.findall(text)}
        for row in rows:
            if row["value"] not in text or row["label"] in remaining:
                issues.append(issue("error", f"{row['label']}: 저장된 문서에서 확인되지 않습니다."))
    return issues