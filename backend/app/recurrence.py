import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import islice

MAX_STEPS = 5000


@dataclass
class Rule:
    frequency: str  # daily | weekly | monthly | yearly
    interval: int
    start_date: date
    weekdays: list[int] = field(default_factory=list)  # 0=월 ... 6=일
    month_day: int | None = None
    month: int | None = None
    end_date: date | None = None
    max_count: int | None = None
    shift: str = "none"  # none | prev | next


def last_day(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def iter_raw(rule: Rule):
    """주말·공휴일 처리 전의 날짜를 순서대로 만듦"""
    start = rule.start_date
    if rule.frequency == "daily":
        for k in range(MAX_STEPS):
            yield start + timedelta(days=k * rule.interval)
    elif rule.frequency == "weekly":
        weekdays = sorted(set(rule.weekdays or [start.weekday()]))
        first_week = start - timedelta(days=start.weekday())
        for k in range(MAX_STEPS):
            week = first_week + timedelta(weeks=k * rule.interval)
            for weekday in weekdays:
                candidate = week + timedelta(days=weekday)
                if candidate >= start:
                    yield candidate
    elif rule.frequency == "monthly":
        day = rule.month_day or start.day
        base = start.year * 12 + start.month - 1
        for k in range(MAX_STEPS):
            year, month = divmod(base + k * rule.interval, 12)
            if year > 9999:
                return
            candidate = date(year, month + 1, min(day, last_day(year, month + 1)))
            if candidate >= start:
                yield candidate
    elif rule.frequency == "yearly":
        month = rule.month or start.month
        day = rule.month_day or start.day
        for k in range(MAX_STEPS):
            year = start.year + k * rule.interval
            if year > 9999:
                return
            candidate = date(year, month, min(day, last_day(year, month)))
            if candidate >= start:
                yield candidate


def nth_raw(rule: Rule, n: int) -> date | None:
    return next(islice(iter_raw(rule), n - 1, n), None)


def shifted(day: date, shift: str, holidays) -> date:
    if shift == "none":
        return day
    step = -1 if shift == "prev" else 1
    for _ in range(14):
        if day.weekday() < 5 and day not in holidays:
            return day
        day += timedelta(days=step)
    return day


def next_due(rule: Rule, last_seq: int, last_due: date | None, holidays=frozenset()):
    """마지막 회차 다음의 (회차 번호, 예정일). 더 없으면 None"""
    n = last_seq + 1
    for _ in range(MAX_STEPS):
        if rule.max_count and n > rule.max_count:
            return None
        raw = nth_raw(rule, n)
        if raw is None or (rule.end_date and raw > rule.end_date):
            return None
        due = shifted(raw, rule.shift, holidays)
        if last_due is None or due > last_due:
            return n, due
        n += 1
    return None