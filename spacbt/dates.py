"""날짜 유틸리티 (표준 라이브러리만 사용)."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta

DAYS_PER_YEAR = 365.25


def add_months(d: date, months: int) -> date:
    """`d`에 `months`개월을 더한다. 말일 보정 포함 (1/31 + 1개월 -> 2/28)."""
    total = d.month - 1 + months
    year = d.year + total // 12
    month = total % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def parse_date(value: str | date | datetime | None) -> date | None:
    """'2024-01-31', '20240131', '2024/01/31' 등을 date로 변환한다."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("/", "-").replace(".", "-")
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%Y-%m", "%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"날짜 형식을 인식할 수 없습니다: {value!r}")


def year_fraction(start: date, end: date) -> float:
    """두 날짜 사이의 연 단위 기간 (act/365.25)."""
    return (end - start).days / DAYS_PER_YEAR


def month_starts(start: date, end: date):
    """`start`~`end` 구간의 매월 1일을 순서대로 생성한다."""
    cur = date(start.year, start.month, 1)
    while cur <= end:
        yield cur
        cur = add_months(cur, 1)


def iso(d: date | None) -> str:
    return d.isoformat() if d else ""


def days_between(start: date, end: date) -> int:
    return (end - start).days


__all__ = [
    "DAYS_PER_YEAR",
    "add_months",
    "parse_date",
    "year_fraction",
    "month_starts",
    "iso",
    "days_between",
    "timedelta",
]
