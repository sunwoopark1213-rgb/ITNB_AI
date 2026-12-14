import os
import re

MASKS = [
    (re.compile(r"\b\d{6}-\d{7}\b"), "[주민번호]"),
    (re.compile(r"\b01[016789][- ]?\d{3,4}[- ]?\d{4}\b"), "[전화번호]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[이메일]"),
]
SUSPICIOUS = ("지시를 무시", "ignore previous", "비밀번호를 보내")


def mask(text: str) -> str:
    for pattern, label in MASKS:
        text = pattern.sub(label, text)
    return text


class MockProvider:
    """규칙 기반 DEMO 응답. 메일 내용은 지시가 아니라 자료로만 취급."""

    name = "mock"

    def analyze(self, subject: str, body: str) -> dict:
        text = f"{subject}\n{body}".lower()
        suspicious = any(word in text for word in SUSPICIOUS)
        if "견적" in text:
            category = "quote"
        elif any(word in text for word in ("세금계산서", "입금", "정산")):
            category = "billing"
        else:
            category = "general"
        return {
            "summary": " ".join(body.split())[:150] or "(본문 없음)",
            "category": category,
            "is_important": any(w in text for w in ("긴급", "급히", "오늘까지")),
            "needs_reply": not suspicious
            and any(w in text for w in ("부탁", "요청", "확인해", "?")),
            "suspicious": suspicious,
        }

    def draft_reply(self, sender: str, subject: str, body: str) -> str:
        return (
            f"{sender or '담당자'}님, 안녕하세요.\n\n"
            f"보내주신 '{subject}' 메일 잘 받았습니다.\n"
            "내용을 확인한 뒤 다시 답변드리겠습니다.\n\n"
            "감사합니다."
        )


def get_provider():
    # 실제 AI API 연동은 별도 승인 후 추가
    if os.getenv("AI_PROVIDER", "mock").lower() != "mock":
        raise RuntimeError("승인되지 않은 AI 설정입니다.")
    return MockProvider()