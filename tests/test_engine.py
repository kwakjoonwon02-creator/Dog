# -*- coding: utf-8 -*-
"""백테스트 엔진 계산 검증."""

import math
import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spacbt.config import StrategyConfig
from spacbt.dataset import Dataset, PriceBook, Spac
from spacbt.dates import add_months, year_fraction
from spacbt.engine import (
    EXIT_LIQUIDATION,
    EXIT_MERGER,
    EXIT_ONGOING,
    EXIT_WINDOW,
    Backtester,
)
from spacbt.scenario import ScenarioAssumptions, run_scenario

LISTING = date(2020, 1, 2)
DEADLINE = date(2023, 1, 2)          # 상장 + 36개월
IPO = 2000.0


def flat_prices(code, start, end, price=2100.0, overrides=None):
    """영업일마다 동일 가격을 채운 시세를 만든다."""
    book = PriceBook()
    d = start
    while d <= end:
        if d.weekday() < 5:
            book.add(code, d, (overrides or {}).get(d, price))
        d += timedelta(days=1)
    return book


def make_ds(outcome, event_date, exit_price=None, price=2100.0, overrides=None,
            listing=LISTING, deadline=DEADLINE):
    last = event_date or date(2023, 6, 30)
    book = flat_prices("900001", listing, last, price, overrides)
    spac = Spac(
        code="900001", name="테스트스팩", listing_date=listing, ipo_price=IPO,
        deadline_date=deadline, outcome=outcome, event_date=event_date,
        exit_price=exit_price,
    )
    return Dataset(spacs=[spac], prices=book)


class TestEntry(unittest.TestCase):
    def test_entry_at_window_open(self):
        """잔존 18개월이 되는 날(2021-07-02) 이후 첫 거래일에 매수한다."""
        ds = make_ds("liquidation", date(2023, 3, 2))
        r = Backtester(ds, StrategyConfig()).run()
        self.assertEqual(len(r.trades), 1)
        self.assertEqual(r.trades[0].entry_date, date(2021, 7, 2))

    def test_window_bounds_follow_config(self):
        """--max-months 24 면 잔존 24개월(2021-01-02) 시점으로 진입이 앞당겨진다."""
        ds = make_ds("liquidation", date(2023, 3, 2))
        r = Backtester(ds, StrategyConfig(entry_max_months=24)).run()
        self.assertEqual(r.trades[0].entry_date, date(2021, 1, 4))  # 1/2는 토요일

    def test_skip_when_merger_before_window(self):
        """진입 윈도우가 열리기 전에 합병이 끝나면 매수 대상이 아니다."""
        ds = make_ds("merger", date(2021, 3, 2), exit_price=3000.0)
        r = Backtester(ds, StrategyConfig()).run()
        self.assertEqual(len(r.trades), 0)
        self.assertEqual(len(r.skips), 1)
        self.assertIn("매수 가능 구간 없음", r.skips[0].reason)

    def test_ongoing_excluded_by_default(self):
        ds = make_ds("ongoing", None)
        r = Backtester(ds, StrategyConfig(as_of=date(2022, 6, 30))).run()
        self.assertEqual(len(r.trades), 0)

    def test_ongoing_included_with_flag(self):
        ds = make_ds("ongoing", None)
        cfg = StrategyConfig(include_ongoing=True, as_of=date(2022, 6, 30))
        r = Backtester(ds, cfg).run()
        self.assertEqual(len(r.trades), 1)
        self.assertEqual(r.trades[0].exit_kind, EXIT_ONGOING)

    def test_share_count_respects_budget_and_fee(self):
        """1억 예산, 2,100원, 수수료 0.015% -> floor(1e8 / 2100.315)."""
        ds = make_ds("liquidation", date(2023, 3, 2), price=2100.0)
        cfg = StrategyConfig()
        r = Backtester(ds, cfg).run()
        t = r.trades[0]
        expected = int(100_000_000 // (2100.0 * (1 + cfg.fee_rate)))
        self.assertEqual(t.shares, expected)
        self.assertLessEqual(t.cost, 100_000_000)
        self.assertAlmostEqual(t.cost, expected * 2100.0 * (1 + cfg.fee_rate), places=6)


class TestLiquidation(unittest.TestCase):
    def test_compound_interest_from_listing(self):
        """청산 반환금 = 공모가 × 1.03^(상장일~청산일 연수)."""
        event = date(2023, 3, 2)
        ds = make_ds("liquidation", event)
        cfg = StrategyConfig()
        r = Backtester(ds, cfg).run()
        t = r.trades[0]
        yrs = year_fraction(LISTING, event)
        self.assertAlmostEqual(t.exit_price, IPO * 1.03 ** yrs, places=6)
        self.assertAlmostEqual(t.proceeds, t.shares * t.exit_price, places=4)
        self.assertEqual(t.exit_kind, EXIT_LIQUIDATION)

    def test_no_sell_tax_on_liquidation(self):
        """예치금 반환에는 증권거래세가 붙지 않는다."""
        ds = make_ds("liquidation", date(2023, 3, 2))
        r = Backtester(ds, StrategyConfig()).run()
        t = r.trades[0]
        self.assertAlmostEqual(t.proceeds / t.shares, t.exit_price, places=8)

    def test_simple_interest(self):
        event = date(2023, 3, 2)
        ds = make_ds("liquidation", event)
        cfg = StrategyConfig(liquidation_compound=False)
        t = Backtester(ds, cfg).run().trades[0]
        yrs = year_fraction(LISTING, event)
        self.assertAlmostEqual(t.exit_price, IPO * (1 + 0.03 * yrs), places=6)

    def test_interest_from_entry(self):
        event = date(2023, 3, 2)
        ds = make_ds("liquidation", event)
        cfg = StrategyConfig(interest_from="entry")
        t = Backtester(ds, cfg).run().trades[0]
        yrs = year_fraction(t.entry_date, event)
        self.assertAlmostEqual(t.exit_price, IPO * 1.03 ** yrs, places=6)
        self.assertLess(t.exit_price, IPO * 1.03 ** year_fraction(LISTING, event))

    def test_custom_rate(self):
        event = date(2023, 3, 2)
        ds = make_ds("liquidation", event)
        t = Backtester(ds, StrategyConfig(liquidation_rate=0.05)).run().trades[0]
        self.assertAlmostEqual(t.exit_price, IPO * 1.05 ** year_fraction(LISTING, event), places=6)

    def test_dividend_tax_applied_to_interest_only(self):
        event = date(2023, 3, 2)
        ds = make_ds("liquidation", event)
        cfg = StrategyConfig(apply_dividend_tax=True)
        t = Backtester(ds, cfg).run().trades[0]
        gross = IPO * 1.03 ** year_fraction(LISTING, event)
        expected = gross - (gross - IPO) * 0.154
        self.assertAlmostEqual(t.exit_price, expected, places=6)

    def test_buying_above_trust_value_can_lose_money(self):
        """예치금보다 비싸게 사면 청산 시 손실이 난다 (2,300원 매수)."""
        ds = make_ds("liquidation", date(2023, 3, 2), price=2300.0)
        t = Backtester(ds, StrategyConfig()).run().trades[0]
        self.assertLess(t.ret, 0)


class TestMerger(unittest.TestCase):
    def test_exit_price_and_costs(self):
        """합병 매도금 = 수량 × 종가 × (1 - 수수료 - 거래세)."""
        event = date(2022, 6, 30)
        ds = make_ds("merger", event, exit_price=3000.0)
        cfg = StrategyConfig()
        t = Backtester(ds, cfg).run().trades[0]
        self.assertEqual(t.exit_kind, EXIT_MERGER)
        self.assertEqual(t.exit_price, 3000.0)
        self.assertAlmostEqual(
            t.proceeds, t.shares * 3000.0 * (1 - cfg.fee_rate - cfg.sell_tax_rate), places=6
        )

    def test_exit_price_from_pricebook_when_absent(self):
        """exit_price 가 비어 있으면 시세에서 최종 거래일 종가를 가져온다."""
        event = date(2022, 6, 30)
        ds = make_ds("merger", event, exit_price=None, price=2100.0,
                     overrides={event: 2750.0})
        t = Backtester(ds, StrategyConfig()).run().trades[0]
        self.assertEqual(t.exit_price, 2750.0)

    def test_merger_floor_option(self):
        """--merger-floor 는 매도가 하한을 예치금 수준으로 올린다."""
        event = date(2022, 6, 30)
        ds = make_ds("merger", event, exit_price=1900.0)
        base = Backtester(ds, StrategyConfig()).run().trades[0]
        floored = Backtester(ds, StrategyConfig(merger_floor_liquidation=True)).run().trades[0]
        self.assertEqual(base.exit_price, 1900.0)
        self.assertGreater(floored.exit_price, base.exit_price)
        self.assertAlmostEqual(floored.exit_price, IPO * 1.03 ** year_fraction(LISTING, event), places=6)

    def test_no_costs_flag(self):
        event = date(2022, 6, 30)
        ds = make_ds("merger", event, exit_price=3000.0)
        cfg = StrategyConfig(fee_rate=0.0, sell_tax_rate=0.0)
        t = Backtester(ds, cfg).run().trades[0]
        self.assertAlmostEqual(t.proceeds, t.shares * 3000.0, places=6)
        self.assertAlmostEqual(t.cost, t.shares * 2100.0, places=6)


class TestWindowExit(unittest.TestCase):
    def test_forced_exit_at_window_close(self):
        """--exit-on-window-exit 는 잔존 6개월 시점(2022-07-02)에 매도한다."""
        ds = make_ds("liquidation", date(2023, 3, 2))
        cfg = StrategyConfig(exit_on_window_exit=True)
        t = Backtester(ds, cfg).run().trades[0]
        self.assertEqual(t.exit_kind, EXIT_WINDOW)
        self.assertLessEqual(t.exit_date, date(2022, 7, 2))
        self.assertGreater(t.exit_date, date(2022, 6, 25))


class TestPortfolioMetrics(unittest.TestCase):
    def test_xirr_single_trade(self):
        """1년 뒤 정확히 +10% 회수 -> XIRR ≈ 10%."""
        ds = make_ds("merger", date(2022, 6, 30), exit_price=3000.0)
        r = Backtester(ds, StrategyConfig()).run()
        t = r.trades[0]
        implied = (t.proceeds / t.cost) ** (365.25 / t.holding_days) - 1
        self.assertAlmostEqual(r.xirr(), implied, places=5)

    def test_totals_consistent(self):
        a = ScenarioAssumptions(n_spacs=40, seed=7)
        r = run_scenario(a, StrategyConfig())
        self.assertAlmostEqual(r.total_pnl, r.total_proceeds - r.total_cost, places=4)
        self.assertAlmostEqual(
            r.total_return, r.total_proceeds / r.total_cost - 1, places=10
        )
        self.assertEqual(r.n, len(r.trades))

    def test_peak_capital_never_exceeds_sum(self):
        a = ScenarioAssumptions(n_spacs=60, seed=11)
        r = run_scenario(a, StrategyConfig())
        peak, _, cnt = r.peak_capital()
        self.assertGreater(peak, 0)
        self.assertLessEqual(peak, r.total_cost)
        self.assertLessEqual(cnt, r.n)

    def test_histogram_counts_all_trades(self):
        a = ScenarioAssumptions(n_spacs=50, seed=3)
        r = run_scenario(a, StrategyConfig())
        self.assertEqual(sum(c for _, c in r.histogram()), r.n)

    def test_by_year_sums_to_total(self):
        a = ScenarioAssumptions(n_spacs=50, seed=5)
        r = run_scenario(a, StrategyConfig())
        self.assertAlmostEqual(sum(y.cost for y in r.by_year()), r.total_cost, places=3)
        self.assertAlmostEqual(sum(y.proceeds for y in r.by_year()), r.total_proceeds, places=3)
        self.assertEqual(sum(y.n for y in r.by_year()), r.n)

    def test_every_spac_is_either_traded_or_skipped(self):
        a = ScenarioAssumptions(n_spacs=80, seed=13)
        cfg = StrategyConfig()
        from spacbt.scenario import build_scenario_dataset
        ds = build_scenario_dataset(a, cfg)
        r = Backtester(ds, cfg).run()
        self.assertEqual(len(r.trades) + len(r.skips), len(ds.spacs))


class TestDates(unittest.TestCase):
    def test_add_months_end_of_month(self):
        self.assertEqual(add_months(date(2024, 1, 31), 1), date(2024, 2, 29))
        self.assertEqual(add_months(date(2023, 1, 31), 1), date(2023, 2, 28))
        self.assertEqual(add_months(date(2023, 3, 15), -18), date(2021, 9, 15))

    def test_window_math_matches_strategy(self):
        """존속기한 - 18개월 ~ 존속기한 - 6개월."""
        self.assertEqual(add_months(DEADLINE, -18), date(2021, 7, 2))
        self.assertEqual(add_months(DEADLINE, -6), date(2022, 7, 2))


class TestConfigValidation(unittest.TestCase):
    def test_rejects_inverted_window(self):
        with self.assertRaises(ValueError):
            StrategyConfig(entry_min_months=24, entry_max_months=6)

    def test_rejects_bad_mode(self):
        with self.assertRaises(ValueError):
            StrategyConfig(entry_mode="weekly")

    def test_liquidation_value_matches_formula(self):
        cfg = StrategyConfig()
        self.assertAlmostEqual(cfg.liquidation_value(2000, 3.0), 2000 * 1.03 ** 3, places=9)
        cfg2 = StrategyConfig(liquidation_compound=False)
        self.assertAlmostEqual(cfg2.liquidation_value(2000, 3.0), 2000 * 1.09, places=9)


if __name__ == "__main__":
    unittest.main(verbosity=2)
