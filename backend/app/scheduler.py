import logging
import os
import time as clock
from datetime import datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.briefing import build_briefing
from app.dashboard import KST
from app.db import engine
from app.models import AuditLog
from app.notify import send_slack
from app.reminders import run_reminders

log = logging.getLogger("scheduler")


def run_once(now: datetime) -> bool:
    target = os.getenv("BRIEFING_TIME", "")  # 예: 09:00, 비우면 자동 전송 안 함
    if not target or now.strftime("%H:%M") < target:
        return False
    day_start = datetime.combine(now.date(), time.min, tzinfo=KST)
    with Session(engine) as db:
        sent = db.scalar(
            select(AuditLog.id)
            .where(
                AuditLog.action == "briefing_auto",
                AuditLog.created_at >= day_start,
            )
            .limit(1)
        )
        if sent or not send_slack(build_briefing(db)):
            return False
        db.add(AuditLog(action="briefing_auto"))
        db.commit()
    return True


def main():
    while True:
        try:
            run_once(datetime.now(KST))
        except Exception as error:
            log.warning("브리핑 실패: %s", type(error).__name__)
        try:
            run_reminders(datetime.now(KST))
        except Exception as error:
            log.warning("정기 업무 알림 실패: %s", type(error).__name__)
        clock.sleep(60)


if __name__ == "__main__":
    main()