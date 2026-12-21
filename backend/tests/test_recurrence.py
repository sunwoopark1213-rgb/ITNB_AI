from datetime import date

from app.recurrence import Rule, next_due


def dues(rule, count, holidays=frozenset()):
    result, seq, last = [], 0, None
    for _ in range(count):
        found = next_due(rule, seq, last, holidays)
        if found is None:
            break
        seq, last = found
        result.append(last)
    return result


def test_monthly_clamps_to_last_day():
    rule = Rule("monthly", 1, date(2027, 1, 31), month_day=31)
    assert dues(rule, 3) == [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)]


def test_monthly_starts_next_month_when_day_has_passed():
    rule = Rule("monthly", 1, date(2027, 1, 20), month_day=15)
    assert dues(rule, 2) == [date(2027, 2, 15), date(2027, 3, 15)]


def test_weekly_with_weekdays():
    assert date(2027, 1, 6).weekday() == 2  # 수요일
    rule = Rule("weekly", 1, date(2027, 1, 6), weekdays=[0, 3])
    assert dues(rule, 4) == [
        date(2027, 1, 7), date(2027, 1, 11), date(2027, 1, 14), date(2027, 1, 18),
    ]


def test_weekly_every_two_weeks():
    rule = Rule("weekly", 2, date(2027, 1, 4), weekdays=[0])
    assert dues(rule, 3) == [date(2027, 1, 4), date(2027, 1, 18), date(2027, 2, 1)]


def test_yearly_leap_day():
    rule = Rule("yearly", 1, date(2028, 2, 29), month=2, month_day=29)
    assert dues(rule, 3) == [date(2028, 2, 29), date(2029, 2, 28), date(2030, 2, 28)]


def test_daily_custom_interval():
    rule = Rule("daily", 3, date(2027, 1, 1))
    assert dues(rule, 3) == [date(2027, 1, 1), date(2027, 1, 4), date(2027, 1, 7)]


def test_end_date_stops_the_rule():
    rule = Rule("monthly", 1, date(2027, 1, 10), month_day=15, end_date=date(2027, 3, 1))
    assert dues(rule, 5) == [date(2027, 1, 15), date(2027, 2, 15)]


def test_max_count_stops_the_rule():
    rule = Rule("monthly", 1, date(2027, 1, 10), month_day=15, max_count=2)
    assert len(dues(rule, 5)) == 2


def test_weekend_and_holiday_shift():
    assert date(2027, 1, 2).weekday() == 5  # 토요일
    base = dict(frequency="monthly", interval=1, start_date=date(2027, 1, 1), month_day=2)
    assert dues(Rule(**base, shift="next"), 1) == [date(2027, 1, 4)]
    assert dues(Rule(**base, shift="prev"), 1) == [date(2027, 1, 1)]
    holiday = frozenset({date(2027, 1, 1)})
    assert dues(Rule(**base, shift="prev"), 1, holiday) == [date(2026, 12, 31)]