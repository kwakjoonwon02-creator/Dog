"""
가정 기반 시나리오 분석.

실제 시세 데이터를 구할 수 없는 환경에서도 전략의 손익 구조를 정량적으로
파악할 수 있도록, **명시적으로 선언된 가정**으로부터 가상 스팩 모집단을
생성하고 이를 실제 백테스트 엔진에 그대로 통과시킨다.

여기서 나오는 숫자는 '과거 실적'이 아니라 '가정에 대한 함수'다.
가정을 바꾸면 결과도 바뀌며, 민감도 표가 그 관계를 보여준다.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, asdict
from datetime import date, timedelta

from .config import StrategyConfig
from .dataset import (
    Dataset,
    OUTCOME_LIQUIDATION,
    OUTCOME_MERGER,
    PriceBook,
    Spac,
)
from .dates import DAYS_PER_YEAR, add_months, year_fraction
from .engine import Backtester, BacktestResult


@dataclass
class ScenarioAssumptions:
    """시나리오를 규정하는 전 가정. 전부 CLI로 조정 가능하다."""

    n_spacs: int = 300
    """생성할 스팩 수."""

    start_year: int = 2015
    end_year: int = 2023
    """스팩 상장이 분포하는 연도 구간."""

    ipo_price: float = 2000.0
    life_months: int = 36
    """공모가와 존속기한(상장 후 개월)."""

    merger_prob: float = 0.55
    """존속기한 내 합병에 성공할 확률."""

    entry_premium_mean: float = 0.020
    entry_premium_sd: float = 0.015
    """잔존 18개월 시점 주가의 공모가 대비 프리미엄 (예: 0.02 -> 2,040원)."""

    merger_exit_premium_mean: float = 0.30
    merger_exit_premium_sd: float = 0.55
    merger_exit_premium_floor: float = -0.03
    """합병 거래정지 직전 최종 거래일 종가의 공모가 대비 프리미엄.
    로그정규 분포로 오른쪽 꼬리를 두껍게 준다 (일부 스팩의 급등을 반영)."""

    merger_month_mean: float = 26.0
    merger_month_sd: float = 5.0
    """합병 거래정지 시점 (상장 후 경과 개월수)."""

    liquidation_lag_months: int = 2
    """존속기한 경과 후 실제 예치금 반환까지 걸리는 기간."""

    seed: int = 20240101

    def to_dict(self) -> dict:
        return asdict(self)

    def describe(self) -> list[str]:
        return [
            f"모집단           : 가상 스팩 {self.n_spacs}종목 ({self.start_year}~{self.end_year}년 상장 분포)",
            f"공모가/존속기한  : {self.ipo_price:,.0f}원 / 상장 후 {self.life_months}개월",
            f"합병 성공확률    : {self.merger_prob:.0%}",
            f"매수 시점 주가   : 공모가 대비 +{self.entry_premium_mean:.1%} (표준편차 {self.entry_premium_sd:.1%})",
            f"합병 매도 주가   : 공모가 대비 +{self.merger_exit_premium_mean:.1%} "
            f"(로그정규, 변동성 {self.merger_exit_premium_sd:.0%}, 하한 {self.merger_exit_premium_floor:+.1%})",
            f"합병 시점        : 상장 후 평균 {self.merger_month_mean:.0f}개월 (표준편차 {self.merger_month_sd:.0f}개월)",
            f"청산 시점        : 존속기한 + {self.liquidation_lag_months}개월",
        ]


# ----------------------------------------------------------------------
def _business_days(start: date, end: date):
    d = start
    step = timedelta(days=1)
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += step


def _lognormal_premium(rng: random.Random, mean: float, sd: float, floor: float) -> float:
    """하한이 `floor`, 기대값이 `mean`인 오른쪽 꼬리가 두꺼운 프리미엄을 뽑는다.

    Z = premium - floor 를 로그정규로 두고 E[Z] = mean - floor 가 되도록
    mu = ln(E[Z]) - sigma^2/2 로 모수를 맞춘다.
    """
    shifted_mean = mean - floor
    if shifted_mean <= 0:
        return floor
    sigma = max(sd, 1e-6)
    mu = math.log(shifted_mean) - 0.5 * sigma * sigma
    return floor + math.exp(rng.gauss(mu, sigma))


def build_scenario_dataset(a: ScenarioAssumptions, cfg: StrategyConfig) -> Dataset:
    """가정으로부터 가상 스팩 모집단 + 일별 시세를 생성한다."""
    rng = random.Random(a.seed)
    spacs: list[Spac] = []
    book = PriceBook()

    span_days = (date(a.end_year, 12, 31) - date(a.start_year, 1, 1)).days

    for i in range(a.n_spacs):
        code = f"S{i:05d}"
        listing = date(a.start_year, 1, 1) + timedelta(days=rng.randint(0, span_days))
        while listing.weekday() >= 5:
            listing += timedelta(days=1)
        deadline = add_months(listing, a.life_months)

        merged = rng.random() < a.merger_prob
        if merged:
            m = rng.gauss(a.merger_month_mean, a.merger_month_sd)
            m = min(max(m, 4.0), a.life_months - 0.5)
            event = listing + timedelta(days=int(m * 30.4375))
            outcome = OUTCOME_MERGER
            premium = _lognormal_premium(
                rng,
                a.merger_exit_premium_mean,
                a.merger_exit_premium_sd,
                a.merger_exit_premium_floor,
            )
            exit_price = round(a.ipo_price * (1.0 + premium) / 5.0) * 5.0
            exit_price = max(exit_price, a.ipo_price * (1.0 + a.merger_exit_premium_floor))
        else:
            event = add_months(deadline, a.liquidation_lag_months)
            outcome = OUTCOME_LIQUIDATION
            exit_price = None

        while event.weekday() >= 5:
            event += timedelta(days=1)

        spacs.append(
            Spac(
                code=code,
                name=f"가상스팩{i + 1:03d}호",
                listing_date=listing,
                ipo_price=a.ipo_price,
                deadline_date=deadline,
                outcome=outcome,
                event_date=event,
                exit_price=exit_price,
                merger_target="가상피합병법인" if merged else "",
            )
        )

        # ---- 시세 경로 생성 ----------------------------------------
        # 스팩 주가는 예치금 가치(공모가 + 이자)를 소폭 웃도는 수준에서 횡보하다가
        # 합병이 가시화되면 상승하는 구조를 따른다.
        last_price_day = event if outcome == OUTCOME_MERGER else deadline
        entry_premium = rng.gauss(a.entry_premium_mean, a.entry_premium_sd)
        announce = (
            event - timedelta(days=int(4 * 30.4375)) if outcome == OUTCOME_MERGER else None
        )
        for d in _business_days(listing, last_price_day):
            yrs = year_fraction(listing, d)
            fair = a.ipo_price * (1.0 + cfg.liquidation_rate) ** yrs
            price = fair * (1.0 + entry_premium)
            if announce and d >= announce and exit_price:
                # 합병 공시 이후 최종 매도가를 향해 수렴
                frac = (d - announce).days / max((event - announce).days, 1)
                price = price + (exit_price - price) * min(frac ** 1.6, 1.0)
            price *= 1.0 + rng.gauss(0.0, 0.006)
            price = max(round(price / 5.0) * 5.0, 5.0)
            book.add(code, d, price)
        if outcome == OUTCOME_MERGER and exit_price:
            # 최종 거래일 종가는 정확히 매도가로 고정
            book.add(code, event, exit_price)

    n_m = sum(1 for s in spacs if s.outcome == OUTCOME_MERGER)
    ds = Dataset(spacs=spacs, prices=book, source="scenario(assumption-driven)")
    ds.source += f" merger={n_m}/{len(spacs)}"
    return ds


def run_scenario(a: ScenarioAssumptions, cfg: StrategyConfig) -> BacktestResult:
    ds = build_scenario_dataset(a, cfg)
    result = Backtester(ds, cfg).run()
    result.dataset_summary = f"[가정 기반 시나리오] {ds.summary()}"
    return result


# ----------------------------------------------------------------------
# 해석적 민감도 분석 (몬테카를로 없이 기대값을 직접 계산)
# ----------------------------------------------------------------------
def expected_trade_return(
    cfg: StrategyConfig,
    ipo_price: float,
    entry_premium: float,
    merger_prob: float,
    merger_exit_premium: float,
    entry_months_left: int,
    life_months: int,
    liquidation_lag_months: int,
    merger_month_mean: float = 26.0,
) -> dict:
    """단일 종목 기대수익률을 손익 구성요소별로 분해한다."""
    buy = ipo_price * (1.0 + entry_premium) * (1.0 + cfg.fee_rate)

    # 합병: 최종 거래일 종가 매도 (수수료 + 거래세 차감)
    merge_px = ipo_price * (1.0 + merger_exit_premium)
    merge_net = merge_px * (1.0 - cfg.fee_rate - cfg.sell_tax_rate)
    merge_ret = merge_net / buy - 1.0

    # 청산: 상장일 기산 (life + lag)개월치 이자가 붙은 예치금 반환
    liq_years = (life_months + liquidation_lag_months) / 12.0
    liq_px = cfg.liquidation_value(ipo_price, liq_years)
    if cfg.apply_dividend_tax:
        liq_px -= max(liq_px - ipo_price, 0.0) * cfg.dividend_tax_rate
    liq_ret = liq_px / buy - 1.0

    exp_ret = merger_prob * merge_ret + (1.0 - merger_prob) * liq_ret

    # 보유기간: 진입은 상장 후 (life - entry_months_left)개월 시점
    entry_month = life_months - entry_months_left
    merge_hold_years = max(merger_month_mean - entry_month, 1.0) / 12.0
    liq_hold_years = (entry_months_left + liquidation_lag_months) / 12.0
    exp_hold = merger_prob * merge_hold_years + (1.0 - merger_prob) * liq_hold_years

    return {
        "buy_price": buy,
        "merger_exit_price": merge_px,
        "merger_return": merge_ret,
        "liquidation_price": liq_px,
        "liquidation_return": liq_ret,
        "expected_return": exp_ret,
        "expected_holding_years": exp_hold,
        "expected_annualized": (1.0 + exp_ret) ** (1.0 / max(exp_hold, 0.01)) - 1.0,
    }


def sensitivity_grid(
    cfg: StrategyConfig,
    a: ScenarioAssumptions,
    merger_probs: list[float],
    exit_premiums: list[float],
) -> list[list[float]]:
    """합병확률 × 합병매도 프리미엄 -> 종목 기대수익률 격자."""
    grid: list[list[float]] = []
    for p in merger_probs:
        row: list[float] = []
        for prem in exit_premiums:
            row.append(
                expected_trade_return(
                    cfg,
                    a.ipo_price,
                    a.entry_premium_mean,
                    p,
                    prem,
                    cfg.entry_max_months,
                    a.life_months,
                    a.liquidation_lag_months,
                    a.merger_month_mean,
                )["expected_return"]
            )
        grid.append(row)
    return grid


def breakeven_merger_prob(
    cfg: StrategyConfig, a: ScenarioAssumptions, exit_premium: float
) -> float | None:
    """총수익 0이 되는 합병 성공확률."""
    lo = expected_trade_return(
        cfg, a.ipo_price, a.entry_premium_mean, 0.0, exit_premium,
        cfg.entry_max_months, a.life_months, a.liquidation_lag_months, a.merger_month_mean,
    )["expected_return"]
    hi = expected_trade_return(
        cfg, a.ipo_price, a.entry_premium_mean, 1.0, exit_premium,
        cfg.entry_max_months, a.life_months, a.liquidation_lag_months, a.merger_month_mean,
    )["expected_return"]
    if lo * hi > 0:
        return None
    return -lo / (hi - lo)


__all__ = [
    "ScenarioAssumptions",
    "build_scenario_dataset",
    "run_scenario",
    "expected_trade_return",
    "sensitivity_grid",
    "breakeven_merger_prob",
]
