"""스팩 마스터 / 시세 데이터 모델과 CSV 입출력."""

from __future__ import annotations

import csv
import os
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from datetime import date

from .dates import add_months, iso, parse_date

OUTCOME_MERGER = "merger"
OUTCOME_LIQUIDATION = "liquidation"
OUTCOME_ONGOING = "ongoing"
VALID_OUTCOMES = (OUTCOME_MERGER, OUTCOME_LIQUIDATION, OUTCOME_ONGOING)

SPAC_FIELDS = [
    "code",
    "name",
    "listing_date",
    "ipo_price",
    "deadline_date",
    "outcome",
    "event_date",
    "exit_price",
    "merger_target",
]
PRICE_FIELDS = ["code", "date", "close", "open"]


def _to_float(value, default=None):
    if value is None:
        return default
    text = str(value).strip().replace(",", "")
    if not text or text.lower() in ("nan", "none", "null", "-"):
        return default
    return float(text)


@dataclass
class Spac:
    """스팩 한 종목의 생애주기 정보."""

    code: str
    name: str
    listing_date: date
    ipo_price: float = 2000.0
    deadline_date: date | None = None
    outcome: str = OUTCOME_ONGOING
    event_date: date | None = None
    """합병: 거래정지 직전 최종 거래일. 청산: 예치금 반환 기준일."""
    exit_price: float | None = None
    """합병 시 최종 거래일 종가를 직접 지정할 때 사용 (없으면 시세에서 조회)."""
    merger_target: str = ""

    def resolve_deadline(self, default_life_months: int) -> date:
        """존속기한. 데이터에 없으면 상장일 + N개월로 가정한다."""
        if self.deadline_date:
            return self.deadline_date
        return add_months(self.listing_date, default_life_months)

    @property
    def is_resolved(self) -> bool:
        return self.outcome in (OUTCOME_MERGER, OUTCOME_LIQUIDATION)

    def to_row(self) -> dict:
        return {
            "code": self.code,
            "name": self.name,
            "listing_date": iso(self.listing_date),
            "ipo_price": f"{self.ipo_price:g}",
            "deadline_date": iso(self.deadline_date),
            "outcome": self.outcome,
            "event_date": iso(self.event_date),
            "exit_price": "" if self.exit_price is None else f"{self.exit_price:g}",
            "merger_target": self.merger_target,
        }

    @classmethod
    def from_row(cls, row: dict) -> "Spac":
        outcome = (row.get("outcome") or OUTCOME_ONGOING).strip().lower()
        if outcome not in VALID_OUTCOMES:
            raise ValueError(
                f"[{row.get('code')}] 알 수 없는 outcome={outcome!r}. "
                f"{VALID_OUTCOMES} 중 하나여야 합니다."
            )
        listing = parse_date(row.get("listing_date"))
        if listing is None:
            raise ValueError(f"[{row.get('code')}] listing_date 가 비어 있습니다.")
        return cls(
            code=str(row["code"]).strip().zfill(6) if str(row["code"]).strip().isdigit() else str(row["code"]).strip(),
            name=(row.get("name") or "").strip(),
            listing_date=listing,
            ipo_price=_to_float(row.get("ipo_price"), 2000.0),
            deadline_date=parse_date(row.get("deadline_date")),
            outcome=outcome,
            event_date=parse_date(row.get("event_date")),
            exit_price=_to_float(row.get("exit_price")),
            merger_target=(row.get("merger_target") or "").strip(),
        )


class PriceBook:
    """종목별 일별 시세. 날짜 오름차순 정렬을 보장한다."""

    def __init__(self) -> None:
        self._dates: dict[str, list[date]] = {}
        self._close: dict[str, list[float]] = {}
        self._open: dict[str, list[float]] = {}
        self._dirty: set[str] = set()

    def add(self, code: str, d: date, close: float, open_: float | None = None) -> None:
        self._dates.setdefault(code, []).append(d)
        self._close.setdefault(code, []).append(close)
        self._open.setdefault(code, []).append(open_ if open_ is not None else close)
        self._dirty.add(code)

    def _ensure_sorted(self, code: str) -> None:
        if code not in self._dirty:
            return
        order = sorted(range(len(self._dates[code])), key=lambda i: self._dates[code][i])
        self._dates[code] = [self._dates[code][i] for i in order]
        self._close[code] = [self._close[code][i] for i in order]
        self._open[code] = [self._open[code][i] for i in order]
        self._dirty.discard(code)

    def has(self, code: str) -> bool:
        return code in self._dates and bool(self._dates[code])

    def trading_days(self, code: str) -> list[date]:
        if code not in self._dates:
            return []
        self._ensure_sorted(code)
        return self._dates[code]

    def price_on(self, code: str, d: date, field_name: str = "close") -> float | None:
        """정확히 해당 일자의 가격. 없으면 None."""
        days = self.trading_days(code)
        i = bisect_left(days, d)
        if i < len(days) and days[i] == d:
            series = self._close[code] if field_name == "close" else self._open[code]
            return series[i]
        return None

    def price_asof(self, code: str, d: date, field_name: str = "close") -> tuple[date, float] | None:
        """`d` 이하의 가장 최근 거래일 가격."""
        days = self.trading_days(code)
        i = bisect_right(days, d) - 1
        if i < 0:
            return None
        series = self._close[code] if field_name == "close" else self._open[code]
        return days[i], series[i]

    def first_day_in_range(self, code: str, lo: date, hi: date) -> date | None:
        """[lo, hi] 구간의 첫 거래일."""
        days = self.trading_days(code)
        i = bisect_left(days, lo)
        if i < len(days) and days[i] <= hi:
            return days[i]
        return None

    def days_in_range(self, code: str, lo: date, hi: date) -> list[date]:
        days = self.trading_days(code)
        return days[bisect_left(days, lo): bisect_right(days, hi)]

    def last_day(self, code: str) -> date | None:
        days = self.trading_days(code)
        return days[-1] if days else None

    def first_day(self, code: str) -> date | None:
        days = self.trading_days(code)
        return days[0] if days else None

    @property
    def codes(self) -> list[str]:
        return sorted(self._dates)

    def global_last_day(self) -> date | None:
        lasts = [self.last_day(c) for c in self._dates]
        lasts = [d for d in lasts if d]
        return max(lasts) if lasts else None

    def __len__(self) -> int:
        return sum(len(v) for v in self._dates.values())


@dataclass
class Dataset:
    spacs: list[Spac] = field(default_factory=list)
    prices: PriceBook = field(default_factory=PriceBook)
    source: str = ""

    def summary(self) -> str:
        n_merger = sum(1 for s in self.spacs if s.outcome == OUTCOME_MERGER)
        n_liq = sum(1 for s in self.spacs if s.outcome == OUTCOME_LIQUIDATION)
        n_ong = sum(1 for s in self.spacs if s.outcome == OUTCOME_ONGOING)
        return (
            f"스팩 {len(self.spacs)}종목 (합병 {n_merger} / 청산 {n_liq} / 진행중 {n_ong}), "
            f"시세 {len(self.prices):,}행"
        )


# ----------------------------------------------------------------------
# CSV I/O
# ----------------------------------------------------------------------
def load_spacs(path: str) -> list[Spac]:
    if not os.path.exists(path):
        raise FileNotFoundError(f"스팩 마스터 파일을 찾을 수 없습니다: {path}")
    out: list[Spac] = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if not (row.get("code") or "").strip():
                continue
            out.append(Spac.from_row(row))
    return out


def load_prices(path: str) -> PriceBook:
    if not os.path.exists(path):
        raise FileNotFoundError(f"시세 파일을 찾을 수 없습니다: {path}")
    book = PriceBook()
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            code = (row.get("code") or "").strip()
            if not code:
                continue
            if code.isdigit():
                code = code.zfill(6)
            d = parse_date(row.get("date"))
            close = _to_float(row.get("close"))
            if d is None or close is None:
                continue
            book.add(code, d, close, _to_float(row.get("open")))
    return book


def load_dataset(spacs_path: str, prices_path: str) -> Dataset:
    ds = Dataset(
        spacs=load_spacs(spacs_path),
        prices=load_prices(prices_path),
        source=f"{spacs_path} + {prices_path}",
    )
    validate(ds)
    return ds


def save_spacs(spacs: list[Spac], path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=SPAC_FIELDS)
        w.writeheader()
        for s in sorted(spacs, key=lambda x: (x.listing_date, x.code)):
            w.writerow(s.to_row())


def save_prices(book: PriceBook, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["code", "date", "close", "open"])
        for code in book.codes:
            days = book.trading_days(code)
            for d in days:
                c = book.price_on(code, d, "close")
                o = book.price_on(code, d, "open")
                w.writerow([code, d.isoformat(), f"{c:g}", f"{o:g}"])


def validate(ds: Dataset) -> list[str]:
    """데이터 정합성 점검. 치명적 오류는 예외, 경고는 리스트로 반환."""
    warnings: list[str] = []
    seen: set[str] = set()
    for s in ds.spacs:
        if s.code in seen:
            raise ValueError(f"종목코드 중복: {s.code}")
        seen.add(s.code)
        if s.is_resolved and s.event_date is None:
            raise ValueError(
                f"[{s.code} {s.name}] outcome={s.outcome} 인데 event_date 가 없습니다."
            )
        if s.event_date and s.event_date < s.listing_date:
            raise ValueError(f"[{s.code} {s.name}] event_date 가 상장일보다 빠릅니다.")
        if s.ipo_price <= 0:
            raise ValueError(f"[{s.code} {s.name}] ipo_price 가 0 이하입니다.")
        if not ds.prices.has(s.code):
            warnings.append(f"[{s.code} {s.name}] 시세 데이터 없음")
    return warnings


__all__ = [
    "Spac",
    "PriceBook",
    "Dataset",
    "load_dataset",
    "load_spacs",
    "load_prices",
    "save_spacs",
    "save_prices",
    "validate",
    "OUTCOME_MERGER",
    "OUTCOME_LIQUIDATION",
    "OUTCOME_ONGOING",
    "SPAC_FIELDS",
    "PRICE_FIELDS",
]
