import pymupdf

WIDTH, HEIGHT = 595, 842  # A4
LEFT, RIGHT, BOTTOM = 40, 555, 790


class Canvas:
    def __init__(self):
        self.pdf = pymupdf.open()
        self.font = pymupdf.Font("cjk")  # 한글을 포함한 내장 글꼴
        self.page = None
        self.add_page()

    def add_page(self):
        if self.page is not None:
            self.flush()
        self.page = self.pdf.new_page(width=WIDTH, height=HEIGHT)
        self.writer = pymupdf.TextWriter(self.page.rect)
        self.y = 60

    def flush(self):
        self.text(WIDTH / 2, 820, str(len(self.pdf)), 8)
        self.writer.write_text(self.page)

    def text(self, x, y, value, size=9):
        if value:
            self.writer.append((x, y), value, font=self.font, fontsize=size)

    def right(self, x, y, value, size=9):
        self.text(x - self.font.text_length(value, fontsize=size), y, value, size)

    def rule(self, y):
        self.page.draw_line((LEFT, y), (RIGHT, y), color=(0.6, 0.6, 0.6), width=0.5)

    def ensure(self, height):
        if self.y + height <= BOTTOM:
            return False
        self.add_page()
        return True

    def wrap(self, value, width, size=9):
        lines, line = [], ""
        for char in " ".join((value or "").split()):
            if line and self.font.text_length(line + char, fontsize=size) > width:
                lines.append(line)
                line = char
            else:
                line += char
        lines.append(line)
        return lines

    def paragraph(self, value, size=9):
        for line in self.wrap(value, RIGHT - LEFT, size):
            self.ensure(14)
            self.text(LEFT, self.y, line, size)
            self.y += 14


def table_header(canvas):
    canvas.rule(canvas.y - 12)
    canvas.text(LEFT, canvas.y, "품명", 10)
    canvas.text(220, canvas.y, "규격", 10)
    canvas.right(370, canvas.y, "수량", 10)
    canvas.right(460, canvas.y, "단가", 10)
    canvas.right(RIGHT, canvas.y, "금액", 10)
    canvas.rule(canvas.y + 6)
    canvas.y += 22


def build_pdf(document, supplier: str) -> bytes:
    canvas = Canvas()
    title = "견 적 서" if document.kind == "quote" else "납 품 서"
    title_width = canvas.font.text_length(title, fontsize=22)
    canvas.text((WIDTH - title_width) / 2, canvas.y, title, 22)
    canvas.y += 36

    canvas.paragraph(f"문서번호: {document.number}", 10)
    canvas.paragraph(f"작성일: {document.issue_date.isoformat()}", 10)
    canvas.paragraph(f"수신: {document.customer_name} 귀중", 10)
    canvas.paragraph(f"공급자: {supplier}", 10)
    canvas.y += 20
    table_header(canvas)

    for item in document.items:
        names = canvas.wrap(item.name, 170)
        specs = canvas.wrap(item.spec, 100)
        height = max(len(names), len(specs)) * 13 + 8
        if canvas.ensure(height):
            table_header(canvas)
        for index, line in enumerate(names):
            canvas.text(LEFT, canvas.y + index * 13, line)
        for index, line in enumerate(specs):
            canvas.text(220, canvas.y + index * 13, line)
        canvas.right(370, canvas.y, f"{item.quantity:,}")
        canvas.right(460, canvas.y, f"{item.unit_price:,}")
        canvas.right(RIGHT, canvas.y, f"{item.amount:,}")
        canvas.y += height
        canvas.rule(canvas.y - 12)

    canvas.ensure(70)
    for label, value in (
        ("공급가액", document.supply_amount),
        ("부가세", document.vat_amount),
        ("합계", document.total_amount),
    ):
        canvas.y += 16
        canvas.text(340, canvas.y, label, 10)
        canvas.right(RIGHT, canvas.y, f"{value:,}", 10)

    canvas.y += 36
    canvas.paragraph(
        "유효기간: 작성일로부터 30일"
        if document.kind == "quote"
        else "인수자:                    (서명)"
    )
    if document.memo:
        canvas.paragraph(f"비고: {document.memo}")
    if document.status == "draft":
        canvas.paragraph("※ 초안 (발행 전)")

    canvas.flush()
    canvas.pdf.subset_fonts()
    data = canvas.pdf.tobytes(garbage=3, deflate=True)
    canvas.pdf.close()
    return data