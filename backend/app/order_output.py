from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.documents import put
from app.pdf import LEFT, RIGHT, Canvas, WIDTH, table_header

STATUS_NOTES = {
    "draft": "※ 초안 (발주 전)",
    "pending": "※ 승인 대기 (발주 전)",
    "cancelled": "※ 취소된 발주서",
}


def header_lines(order):
    lines = [
        ("문서번호", order.number),
        ("발주일", order.order_date.isoformat()),
        ("수신", f"{order.supplier_name} 귀중"),
        ("발주처", None),
        ("납기", order.delivery_date.isoformat() if order.delivery_date else "-"),
    ]
    if order.is_urgent:
        lines.append(("구분", "긴급 발주"))
    return lines


def build_order_excel(order, company: str) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = "발주서"
    for letter, width in zip("ABCDE", (32, 20, 10, 16, 18)):
        sheet.column_dimensions[letter].width = width

    sheet.merge_cells("A1:E1")
    heading = put(sheet, 1, 1, "발 주 서")
    heading.font = Font(size=22, bold=True)
    heading.alignment = Alignment(horizontal="center")

    row = 3
    for label, value in header_lines(order):
        put(sheet, row, 1, label).font = Font(bold=True)
        put(sheet, row, 2, company if value is None else value)
        row += 1

    row = 9
    line = Side(style="thin", color="999999")
    border = Border(left=line, right=line, top=line, bottom=line)
    for column, label in enumerate(("품명", "규격", "수량", "단가", "금액"), start=1):
        cell = put(sheet, row, column, label)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="DCE6F1")
        cell.border = border

    for item in order.items:
        row += 1
        values = (item.name, item.spec, item.quantity, item.unit_price, item.amount)
        for column, value in enumerate(values, start=1):
            cell = put(sheet, row, column, value)
            cell.border = border
            if column >= 3:
                cell.number_format = "#,##0"

    for label, value in (
        ("공급가액", order.supply_amount),
        ("부가세", order.vat_amount),
        ("합계", order.total_amount),
    ):
        row += 1 if label != "공급가액" else 2
        put(sheet, row, 4, label).font = Font(bold=True)
        put(sheet, row, 5, value).number_format = "#,##0"

    row += 2
    if order.delivery_terms:
        put(sheet, row, 1, f"납품 조건: {order.delivery_terms}")
        row += 1
    if order.memo:
        put(sheet, row, 1, f"비고: {order.memo}")
        row += 1
    if order.status in STATUS_NOTES:
        put(sheet, row, 1, STATUS_NOTES[order.status])

    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToHeight = 0
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def build_order_pdf(order, company: str) -> bytes:
    canvas = Canvas()
    title = "발 주 서"
    width = canvas.font.text_length(title, fontsize=22)
    canvas.text((WIDTH - width) / 2, canvas.y, title, 22)
    canvas.y += 36

    for label, value in header_lines(order):
        canvas.paragraph(f"{label}: {company if value is None else value}", 10)
    if order.delivery_terms:
        canvas.paragraph(f"납품 조건: {order.delivery_terms}", 10)
    canvas.y += 20
    table_header(canvas)

    for item in order.items:
        names = canvas.wrap(item.name, 170)
        specs = canvas.wrap(item.spec, 100)
        height = max(len(names), len(specs)) * 13 + 8
        if canvas.ensure(height):
            table_header(canvas)
        for index, text in enumerate(names):
            canvas.text(LEFT, canvas.y + index * 13, text)
        for index, text in enumerate(specs):
            canvas.text(220, canvas.y + index * 13, text)
        canvas.right(370, canvas.y, f"{item.quantity:,}")
        canvas.right(460, canvas.y, f"{item.unit_price:,}")
        canvas.right(RIGHT, canvas.y, f"{item.amount:,}")
        canvas.y += height
        canvas.rule(canvas.y - 12)

    canvas.ensure(70)
    for label, value in (
        ("공급가액", order.supply_amount),
        ("부가세", order.vat_amount),
        ("합계", order.total_amount),
    ):
        canvas.y += 16
        canvas.text(340, canvas.y, label, 10)
        canvas.right(RIGHT, canvas.y, f"{value:,}", 10)

    canvas.y += 36
    if order.memo:
        canvas.paragraph(f"비고: {order.memo}")
    if order.status in STATUS_NOTES:
        canvas.paragraph(STATUS_NOTES[order.status])

    canvas.flush()
    canvas.pdf.subset_fonts()
    data = canvas.pdf.tobytes(garbage=3, deflate=True)
    canvas.pdf.close()
    return data