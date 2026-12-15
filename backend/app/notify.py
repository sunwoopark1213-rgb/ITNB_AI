import json
import logging
import os
import time
import urllib.request

log = logging.getLogger("notify")
_last_error_alert = None


def enabled() -> bool:
    url = os.getenv("SLACK_WEBHOOK_URL", "")
    return os.getenv("SLACK_ENABLED", "false").lower() == "true" and url.startswith(
        "https://hooks.slack.com/"
    )


def send_slack(text: str) -> bool:
    if not enabled():
        return False
    try:
        request = urllib.request.Request(
            os.environ["SLACK_WEBHOOK_URL"],
            data=json.dumps({"text": text}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status == 200
    except Exception as error:  # URL이 로그에 남지 않게 오류 종류만 기록
        log.warning("Slack 전송 실패: %s", type(error).__name__)
        return False


def error_alert(method: str, error_name: str):
    # 반복 오류로 채널이 도배되지 않게 10분에 한 번만 전송
    global _last_error_alert
    now = time.monotonic()
    if _last_error_alert is not None and now - _last_error_alert < 600:
        return
    _last_error_alert = now
    send_slack(f"[DEMO] 서버 오류: {method} 요청, {error_name}")