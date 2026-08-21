"""스팩 백테스트 엔진."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from datetime import date, timedelta

from .config import StrategyConfig
from .dataset import (
    Dataset,
    OUTCOME_LIQUIDATION,
    OUTCOME_MERGER,
    OUTCOME_ONGOING,
    Spac,
)
from .dates import DAYS_PER_YEAR, add_months, iso, month_starts, year_fraction

EXIT_MERGER = "merger"
EXIT_LIQUIDATION = "liquidation"
EXIT_WINDOW = "window_exit"
EXIT_ONGOING = "ongoing"

EXIT_LABEL = {
    EXIT_MERGER: "합병매도",
    EXIT_LIQUIDATION: "청산반환",
    EXIT_WINDOW: "구간이탈",
    EXIT_ONGOING: "보유중",
}


@dataclass
class Trade:
    """체결된 한 건의 포지션."""

    code: str
    name: str
    entry_date: date
    entry_price: float
    shares: int
    cost: float
    exit_kind: str
    exit_date: date
    exit_price: float
    proceeds: float
    ipo_price: float
    deadline_date: date
    months_left_at_entry: float
    merger_target: str = ""
    note: str = ""

    @property
    def pnl(self) -> float:
        return self.proceeds - self.cost

    @property
    def ret(self) -> float:
        return self.proceeds / self.cost - 1.0 if self.cost else 0.0

    @property
    def holding_days(self) -> int:
        return (self.exit_date - self.entry_date).days

    @property
    def holding_years(self) -> float:
        return max(self.holding_days, 1) / DAYS_PER_YEAR

    @property
    def cagr(self) -> float:
        if self.cost <= 0 or self.proceeds <= 0:
            return -1.0
        return (self.proceeds / self.cost) ** (1.0 / self.holding_years) - 1.0

    @property
    def is_win(self) -> bool:
        return self.proceeds > self.cost


@dataclass
class Skip:
    code: str
    name: str
    reason: str


@dataclass
class YearStat:
    year: int
    n: int
    n_merger: int
    n_liquidation: int
    cost: float
    proceeds: float

    @property
    def pnl(self) -> float:
        return self.proceeds - self.cost

    @property
    def ret(self) -> float:
        return self.proceeds / self.cost - 1.0 if self.cost else 0.0


@dataclass
class BacktestResult:
    config: StrategyConfig
    trades: list[Trade] = field(default_factory=list)
    skips: list[Skip] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    dataset_summary: str = ""

    # -- 기본 집계 ----------------------------------------------------
    @property
    def closed(self) -> list[Trade]:
        """평가가 확정된 거래(진행중 제외)."""
        return [t for t in self.trades if t.exit_kind != EXIT_ONGOING]

    @property
    def n(self) -> int:
        return len(self.trades)

    def count(self, kind: str) -> int:
        return sum(1 for t in self.trades if t.exit_kind == kind)

    @property
    def total_cost(self) -> float:
        return sum(t.cost for t in self.trades)

    @property
    def total_proceeds(self) -> float:
        return sum(t.proceeds for t in self.trades)

    @property
    def total_pnl(self) -> float:
        return self.total_proceeds - self.total_cost

    @property
    def total_return(self) -> float:
        return self.total_proceeds / self.total_cost - 1.0 if self.total_cost else 0.0

    @property
    def returns(self) -> list[float]:
        return [t.ret for t in self.trades]

    @property
    def win_rate(self) -> float:
        return sum(1 for t in self.trades if t.is_win) / self.n if self.n else 0.0

    @property
    def avg_return(self) -> float:
        return statistics.fmean(self.returns) if self.trades else 0.0

    @property
    def median_return(self) -> float:
        return statistics.median(self.returns) if self.trades else 0.0

    @property
    def stdev_return(self) -> float:
        return statistics.pstdev(self.returns) if len(self.trades) > 1 else 0.0

    @property
    def best(self) -> Trade | None:
        return max(self.trades, key=lambda t: t.ret) if self.trades else None

    @property
    def worst(self) -> Trade | None:
        return min(self.trades, key=lambda t: t.ret) if self.trades else None

    @property
    def avg_holding_days(self) -> float:
        return statistics.fmean([t.holding_days for t in self.trades]) if self.trades else 0.0

    @property
    def avg_cagr(self) -> float:
        return statistics.fmean([t.cagr for t in self.trades]) if self.trades else 0.0

    @property
    def sharpe(self) -> float:
        """종목 연환산수익률 기준 단순 샤프지수."""
        if len(self.trades) < 2:
            return 0.0
        cagrs = [t.cagr for t in self.trades]
        sd = statistics.pstdev(cagrs)
        if sd == 0:
            return 0.0
        return (statistics.fmean(cagrs) - self.config.risk_free_rate) / sd

    # -- 자금 흐름 ----------------------------------------------------
    def cashflows(self) -> list[tuple[date, float]]:
        flows: list[tuple[date, float]] = []
        for t in self.trades:
            flows.append((t.entry_date, -t.cost))
            flows.append((t.exit_date, t.proceeds))
        return sorted(flows, key=lambda x: x[0])

    def xirr(self) -> float | None:
        """실제 현금흐름 기준 내부수익률(연율)."""
        flows = self.cashflows()
        if len(flows) < 2:
            return None
        t0 = flows[0][0]

        def npv(rate: float) -> float:
            total = 0.0
            for d, amount in flows:
                total += amount / (1.0 + rate) ** ((d - t0).days / DAYS_PER_YEAR)
            return total

        lo, hi = -0.9999, 10.0
        f_lo, f_hi = npv(lo), npv(hi)
        if f_lo * f_hi > 0:
            return None
        for _ in range(300):
            mid = (lo + hi) / 2.0
            f_mid = npv(mid)
            if abs(f_mid) < 1e-9:
                return mid
            if f_lo * f_mid <= 0:
                hi, f_hi = mid, f_mid
            else:
                lo, f_lo = mid, f_mid
        return (lo + hi) / 2.0

    def exposure_curve(self) -> list[tuple[date, float, int]]:
        """(일자, 투자원금 잔액, 보유 종목수) 시계열."""
        events: list[tuple[date, float, int]] = []
        for t in self.trades:
            events.append((t.entry_date, t.cost, 1))
            events.append((t.exit_date, -t.cost, -1))
        events.sort(key=lambda x: x[0])
        curve: list[tuple[date, float, int]] = []
        cap = 0.0
        cnt = 0
        for d, delta, dn in events:
            cap += delta
            cnt += dn
            if curve and curve[-1][0] == d:
                curve[-1] = (d, cap, cnt)
            else:
                curve.append((d, cap, cnt))
        return curve

    def peak_capital(self) -> tuple[float, date | None, int]:
        """최대 동시 투자금액과 그 시점, 그때의 보유 종목수."""
        curve = self.exposure_curve()
        if not curve:
            return 0.0, None, 0
        d, cap, cnt = max(curve, key=lambda x: x[1])
        return cap, d, cnt

    def by_year(self) -> list[YearStat]:
        buckets: dict[int, YearStat] = {}
        for t in self.trades:
            y = t.exit_date.year
            b = buckets.setdefault(y, YearStat(y, 0, 0, 0, 0.0, 0.0))
            b.n += 1
            b.n_merger += 1 if t.exit_kind == EXIT_MERGER else 0
            b.n_liquidation += 1 if t.exit_kind == EXIT_LIQUIDATION else 0
            b.cost += t.cost
            b.proceeds += t.proceeds
        return [buckets[y] for y in sorted(buckets)]

    def histogram(self, bins: list[float] | None = None) -> list[tuple[str, int]]:
        if bins is None:
            bins = [-0.20, -0.10, -0.05, 0.0, 0.05, 0.10, 0.20, 0.50, 1.00]
        labels: list[tuple[str, int]] = []
        rets = sorted(self.returns)
        edges = [-math.inf] + bins + [math.inf]
        for i in range(len(edges) - 1):
            lo, hi = edges[i], edges[i + 1]
            cnt = sum(1 for r in rets if lo <= r < hi)
            if lo == -math.inf:
                label = f"       ~ {hi:+.0%}"
            elif hi == math.inf:
                label = f"{lo:+.0%} ~       "
            else:
                label = f"{lo:+.0%} ~ {hi:+.0%}"
            labels.append((label, cnt))
        return labels


class Backtester:
    """데이터셋 + 설정 -> 백테스트 결과."""

    def __init__(self, dataset: Dataset, config: StrategyConfig | None = None) -> None:
        self.ds = dataset
        self.cfg = config or StrategyConfig()

    # ------------------------------------------------------------------
    def run(self) -> BacktestResult:
        cfg = self.cfg
        result = BacktestResult(config=cfg, dataset_summary=self.ds.summary())
        as_of = cfg.as_of or self.ds.prices.global_last_day() or date.today()

        for spac in sorted(self.ds.spacs, key=lambda s: (s.listing_date, s.code)):
            try:
                trade, skip = self._evaluate(spac, as_of)
            except Exception as exc:  # 데이터 이상 종목은 건너뛰되 사유를 남긴다
                result.skips.append(Skip(spac.code, spac.name, f"오류: {exc}"))
                continue
            if trade is not None:
                result.trades.append(trade)
            elif skip is not None:
                result.skips.append(skip)

        result.trades.sort(key=lambda t: (t.entry_date, t.code))
        return result

    # ------------------------------------------------------------------
    def _evaluate(self, s: Spac, as_of: date) -> tuple[Trade | None, Skip | None]:
        cfg = self.cfg
        book = self.ds.prices

        if not book.has(s.code):
            return None, Skip(s.code, s.name, "시세 데이터 없음")

        deadline = s.resolve_deadline(cfg.default_life_months)
        window_open = add_months(deadline, -cfg.entry_max_months)
        window_close = add_months(deadline, -cfg.entry_min_months)

        # 이벤트(합병 거래정지 / 청산) 발생일 = 매수 가능 상한
        if s.is_resolved:
            if s.event_date is None:
                return None, Skip(s.code, s.name, "event_date 없음")
            hard_stop = s.event_date - timedelta(days=1)
        else:
            hard_stop = as_of

        lo = max(window_open, s.listing_date)
        hi = min(window_close, hard_stop)
        if lo > hi:
            reason = (
                f"매수 가능 구간 없음 "
                f"(윈도우 {iso(window_open)}~{iso(window_close)}, "
                f"상장 {iso(s.listing_date)}, 이벤트 {iso(s.event_date) or '미발생'})"
            )
            return None, Skip(s.code, s.name, reason)

        entry_date = self._pick_entry_date(s.code, lo, hi)
        if entry_date is None:
            return None, Skip(
                s.code, s.name, f"윈도우 구간({iso(lo)}~{iso(hi)})에 거래일 없음"
            )

        if cfg.start and entry_date < cfg.start:
            return None, Skip(s.code, s.name, f"매수일 {iso(entry_date)} < 시작일 필터")
        if cfg.end and entry_date > cfg.end:
            return None, Skip(s.code, s.name, f"매수일 {iso(entry_date)} > 종료일 필터")

        quote = book.price_on(s.code, entry_date, cfg.entry_price_field)
        if quote is None or quote <= 0:
            return None, Skip(s.code, s.name, f"{iso(entry_date)} 매수가 없음")

        # 슬리피지를 얹은 실제 체결가
        entry_price = quote * (1.0 + cfg.slippage_rate)

        # 정액 매수: 수수료 포함 예산 안에서 살 수 있는 최대 주식수
        unit_cost = entry_price * (1.0 + cfg.fee_rate)
        shares = int(cfg.budget_per_spac // unit_cost)
        if shares <= 0:
            return None, Skip(s.code, s.name, "예산으로 1주도 매수 불가")
        cost = shares * unit_cost

        months_left = (deadline - entry_date).days / 30.4375

        exit_info = self._resolve_exit(s, entry_date, shares, deadline, window_close, as_of)
        if exit_info is None:
            return None, Skip(
                s.code, s.name, "진행중 스팩 (--include-ongoing 으로 포함 가능)"
            )
        kind, exit_date, exit_price, proceeds, note = exit_info

        return (
            Trade(
                code=s.code,
                name=s.name,
                entry_date=entry_date,
                entry_price=entry_price,
                shares=shares,
                cost=cost,
                exit_kind=kind,
                exit_date=exit_date,
                exit_price=exit_price,
                proceeds=proceeds,
                ipo_price=s.ipo_price,
                deadline_date=deadline,
                months_left_at_entry=months_left,
                merger_target=s.merger_target,
                note=note,
            ),
            None,
        )

    # ------------------------------------------------------------------
    def _pick_entry_date(self, code: str, lo: date, hi: date) -> date | None:
        book = self.ds.prices
        if self.cfg.entry_mode == "first":
            return book.first_day_in_range(code, lo, hi)
        # monthly: 매월 첫 거래일에 스크리닝
        for ms in month_starts(lo, hi):
            d = book.first_day_in_range(code, max(ms, lo), hi)
            if d is None:
                continue
            # 해당 월의 첫 거래일이어야 한다
            if d.year == ms.year and d.month == ms.month:
                return d
        return book.first_day_in_range(code, lo, hi)

    # ------------------------------------------------------------------
    def _liquidation_per_share(self, s: Spac, entry_date: date, exit_date: date) -> float:
        cfg = self.cfg
        basis = s.listing_date if cfg.interest_from == "listing" else entry_date
        years = year_fraction(basis, exit_date)
        gross = cfg.liquidation_value(s.ipo_price, years)
        if cfg.apply_dividend_tax:
            interest = max(gross - s.ipo_price, 0.0)
            gross -= interest * cfg.dividend_tax_rate
        return gross

    def _fill_sell(self, price: float) -> float:
        """슬리피지를 반영한 매도 체결가."""
        return price * (1.0 - self.cfg.slippage_rate)

    def _sell_net(self, shares: int, price: float) -> float:
        cfg = self.cfg
        return shares * price * (1.0 - cfg.fee_rate - cfg.sell_tax_rate)

    # ------------------------------------------------------------------
    def _resolve_exit(
        self,
        s: Spac,
        entry_date: date,
        shares: int,
        deadline: date,
        window_close: date,
        as_of: date,
    ):
        cfg = self.cfg
        book = self.ds.prices

        # (1) 구간 이탈 시 강제 매도 옵션
        if cfg.exit_on_window_exit:
            event = s.event_date if s.is_resolved else None
            if event is None or window_close < event:
                got = book.price_asof(s.code, window_close, "close")
                if got and got[0] >= entry_date:
                    d, px = got
                    px = self._fill_sell(px)
                    return (
                        EXIT_WINDOW,
                        d,
                        px,
                        self._sell_net(shares, px),
                        f"잔존 {cfg.entry_min_months}개월 시점 강제매도",
                    )

        # (2) 합병 성공: 거래정지 직전 최종 거래일 종가 매도
        if s.outcome == OUTCOME_MERGER:
            exit_date = s.event_date
            px = s.exit_price
            if px is None:
                got = book.price_asof(s.code, exit_date, "close")
                if got is None:
                    raise ValueError(f"합병 종목인데 {iso(exit_date)} 이전 시세가 없음")
                exit_date, px = got
            px = self._fill_sell(px)
            note = f"합병: {s.merger_target}" if s.merger_target else "합병"
            if cfg.merger_floor_liquidation:
                floor = self._liquidation_per_share(s, entry_date, exit_date)
                if floor > px:
                    px = floor
                    note += " (주식매수청구권 하한 적용)"
            return EXIT_MERGER, exit_date, px, self._sell_net(shares, px), note

        # (3) 합병 실패 -> 해산/청산: 신탁 예치금 반환
        if s.outcome == OUTCOME_LIQUIDATION:
            exit_date = s.event_date
            per_share = self._liquidation_per_share(s, entry_date, exit_date)
            basis = "상장일" if cfg.interest_from == "listing" else "매수일"
            years = year_fraction(
                s.listing_date if cfg.interest_from == "listing" else entry_date, exit_date
            )
            note = (
                f"청산: 공모가 {s.ipo_price:,.0f}원 × 연{cfg.liquidation_rate:.1%} "
                f"{'복리' if cfg.liquidation_compound else '단리'} {years:.2f}년({basis} 기산)"
            )
            return EXIT_LIQUIDATION, exit_date, per_share, shares * per_share, note

        # (4) 진행중
        if cfg.include_ongoing:
            got = book.price_asof(s.code, as_of, "close")
            if got and got[0] >= entry_date:
                d, px = got
                px = self._fill_sell(px)
                return (
                    EXIT_ONGOING,
                    d,
                    px,
                    self._sell_net(shares, px),
                    f"미확정: {iso(d)} 종가 평가",
                )
        return None


__all__ = [
    "Backtester",
    "BacktestResult",
    "Trade",
    "Skip",
    "YearStat",
    "EXIT_MERGER",
    "EXIT_LIQUIDATION",
    "EXIT_WINDOW",
    "EXIT_ONGOING",
    "EXIT_LABEL",
]
