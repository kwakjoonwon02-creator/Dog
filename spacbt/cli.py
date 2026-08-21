"""명령행 인터페이스."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__
from .config import StrategyConfig
from .dataset import (
    PRICE_FIELDS,
    SPAC_FIELDS,
    load_dataset,
    validate,
)
from .engine import Backtester
from .report import (
    hr,
    pad,
    row,
    pct,
    render_console,
    title,
    write_csv,
    write_json,
    write_markdown,
)
from .scenario import (
    ScenarioAssumptions,
    breakeven_merger_prob,
    expected_trade_return,
    run_scenario,
    sensitivity_grid,
)

DEFAULT_SPACS = "data/spacs.csv"
DEFAULT_PRICES = "data/prices.csv"


# ----------------------------------------------------------------------
def add_strategy_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("전략 조건")
    g.add_argument("--max-months", type=int, default=18,
                   help="잔존 존속기한 상한(개월). 기본 18 (1년 6개월)")
    g.add_argument("--min-months", type=int, default=6,
                   help="잔존 존속기한 하한(개월). 기본 6")
    g.add_argument("--budget", type=float, default=100_000_000,
                   help="종목당 매수금액(원). 기본 100000000 (1억)")
    g.add_argument("--life-months", type=int, default=36,
                   help="존속기한 정보가 없을 때 가정할 기간(개월). 기본 36")
    g.add_argument("--entry-mode", choices=("first", "monthly"), default="first",
                   help="진입 시점. first=조건충족 첫 거래일, monthly=매월 첫 거래일 스크리닝")
    g.add_argument("--entry-price", choices=("close", "open"), default="close",
                   help="매수 체결가 기준. 기본 close")

    g2 = p.add_argument_group("청산 가정")
    g2.add_argument("--liq-rate", type=float, default=0.03,
                    help="일반 청산 시 연이자율. 기본 0.03 (3%%)")
    g2.add_argument("--simple-interest", action="store_true",
                    help="청산 이자를 단리로 계산 (기본은 복리)")
    g2.add_argument("--interest-from", choices=("listing", "entry"), default="listing",
                    help="이자 기산일. listing=상장일(실제 스팩 구조), entry=매수일")

    g3 = p.add_argument_group("비용 / 세금")
    g3.add_argument("--fee", type=float, default=0.00015, help="편도 수수료율. 기본 0.00015")
    g3.add_argument("--sell-tax", type=float, default=0.0015,
                    help="매도 증권거래세율. 기본 0.0015")
    g3.add_argument("--slippage", type=float, default=0.0,
                    help="체결 슬리피지율. 스팩은 거래량이 적어 1억 주문 시 실제로 발생. 예: 0.003")
    g3.add_argument("--no-costs", action="store_true", help="수수료·거래세·슬리피지를 0으로 둔다")
    g3.add_argument("--apply-dividend-tax", action="store_true",
                    help="청산 이자에 배당소득세 15.4%%를 적용")
    g3.add_argument("--dividend-tax", type=float, default=0.154, help="배당소득세율")

    g4 = p.add_argument_group("보유 규칙 / 기간")
    g4.add_argument("--exit-on-window-exit", action="store_true",
                    help="잔존 하한 시점에 강제 매도 (기본은 합병/청산까지 보유)")
    g4.add_argument("--merger-floor", action="store_true",
                    help="합병 매도가 하한을 예치금 수준으로 가정 (주식매수청구권)")
    g4.add_argument("--include-ongoing", action="store_true",
                    help="아직 합병/청산되지 않은 진행중 스팩도 기준일 종가로 평가")
    g4.add_argument("--start", default=None, help="매수일 기준 시작일 (YYYY-MM-DD)")
    g4.add_argument("--end", default=None, help="매수일 기준 종료일 (YYYY-MM-DD)")
    g4.add_argument("--as-of", default=None, help="진행중 스팩 평가 기준일")
    g4.add_argument("--risk-free", type=float, default=0.03, help="샤프지수용 무위험수익률")


def add_output_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("출력")
    g.add_argument("--csv", default=None, help="종목별 매매내역 CSV 저장 경로")
    g.add_argument("--json", default=None, help="전체 결과 JSON 저장 경로")
    g.add_argument("--md", default=None, help="Markdown 리포트 저장 경로")
    g.add_argument("--show-trades", type=int, default=60,
                   help="콘솔에 표시할 거래 수. 0이면 전체")
    g.add_argument("--show-skips", type=int, default=15,
                   help="콘솔에 표시할 제외 종목 수. 0이면 전체")


def build_config(args) -> StrategyConfig:
    fee = 0.0 if args.no_costs else args.fee
    sell_tax = 0.0 if args.no_costs else args.sell_tax
    return StrategyConfig(
        entry_max_months=args.max_months,
        entry_min_months=args.min_months,
        budget_per_spac=args.budget,
        default_life_months=args.life_months,
        entry_mode=args.entry_mode,
        entry_price_field=args.entry_price,
        liquidation_rate=args.liq_rate,
        liquidation_compound=not args.simple_interest,
        interest_from=args.interest_from,
        fee_rate=fee,
        sell_tax_rate=sell_tax,
        slippage_rate=0.0 if args.no_costs else args.slippage,
        dividend_tax_rate=args.dividend_tax,
        apply_dividend_tax=args.apply_dividend_tax,
        exit_on_window_exit=args.exit_on_window_exit,
        merger_floor_liquidation=args.merger_floor,
        include_ongoing=args.include_ongoing,
        start=args.start,
        end=args.end,
        as_of=args.as_of,
        risk_free_rate=args.risk_free,
    )


def emit_outputs(result, args) -> None:
    if args.csv:
        write_csv(result, args.csv)
        print(f"\n[저장] 매매내역 CSV -> {args.csv}")
    if args.json:
        write_json(result, args.json)
        print(f"[저장] 결과 JSON    -> {args.json}")
    if args.md:
        write_markdown(result, args.md)
        print(f"[저장] Markdown     -> {args.md}")


# ----------------------------------------------------------------------
def cmd_run(args) -> int:
    cfg = build_config(args)
    try:
        ds = load_dataset(args.spacs, args.prices)
    except FileNotFoundError as exc:
        print(f"오류: {exc}", file=sys.stderr)
        print(
            "\n실데이터가 아직 없다면 다음 중 하나를 실행하세요.\n"
            "  python3 spac_backtest.py fetch        # KRX에서 실데이터 수집 (인터넷 필요)\n"
            "  python3 spac_backtest.py template     # 직접 입력할 CSV 양식 생성\n"
            "  python3 spac_backtest.py scenario     # 가정 기반 시나리오 분석 (데이터 불필요)",
            file=sys.stderr,
        )
        return 2

    result = Backtester(ds, cfg).run()
    result.warnings = validate(ds)
    print(render_console(result, args.show_trades, args.show_skips))
    emit_outputs(result, args)
    return 0


# ----------------------------------------------------------------------
def cmd_scenario(args) -> int:
    cfg = build_config(args)
    a = ScenarioAssumptions(
        n_spacs=args.n,
        start_year=args.scen_start_year,
        end_year=args.scen_end_year,
        ipo_price=args.ipo_price,
        life_months=args.life_months,
        merger_prob=args.merger_prob,
        entry_premium_mean=args.entry_premium,
        entry_premium_sd=args.entry_premium_sd,
        merger_exit_premium_mean=args.exit_premium,
        merger_exit_premium_sd=args.exit_premium_sd,
        merger_month_mean=args.merger_month,
        merger_month_sd=args.merger_month_sd,
        liquidation_lag_months=args.liq_lag,
        seed=args.seed,
    )

    print(title("⚠ 가정 기반 시나리오 분석 — 실제 과거 데이터가 아닙니다"))
    print("  아래 숫자는 과거 실적이 아니라 다음 가정들의 결과물입니다.")
    print("  실제 백테스트는 `fetch` 로 KRX 실데이터를 받은 뒤 `run` 을 실행하세요.\n")
    for line in a.describe():
        print(f"   {line}")
    print(
        "\n   ※ scenario 모드에서 --liq-rate 는 청산 반환금뿐 아니라 주가 경로(스팩 주가가\n"
        "      예치금 가치를 추종한다는 가정)까지 함께 바꿉니다. 매수가도 같이 움직이므로\n"
        "      이자율만의 순효과를 보려면 고정 데이터셋에 run 을 쓰세요."
    )

    if args.export_dataset:
        from .dataset import save_prices, save_spacs
        from .scenario import build_scenario_dataset

        ds = build_scenario_dataset(a, cfg)
        sp = f"{args.export_dataset}_spacs.csv"
        pp = f"{args.export_dataset}_prices.csv"
        save_spacs(ds.spacs, sp)
        save_prices(ds.prices, pp)
        print(f"\n[저장] 시나리오 데이터셋 -> {sp}, {pp}")

    result = run_scenario(a, cfg)
    print(render_console(result, args.show_trades, args.show_skips))

    # ---------------- 손익 구조 분해 ----------------
    comp = expected_trade_return(
        cfg, a.ipo_price, a.entry_premium_mean, a.merger_prob,
        a.merger_exit_premium_mean, cfg.entry_max_months,
        a.life_months, a.liquidation_lag_months, a.merger_month_mean,
    )
    print(title("종목 1건의 손익 구조 (기대값 분해)"))
    print(f"  매수단가(수수료 포함)      : {comp['buy_price']:,.1f}원")
    print(f"  합병 시 매도가             : {comp['merger_exit_price']:,.1f}원  -> 수익률 {pct(comp['merger_return'])}")
    print(f"  청산 시 반환가             : {comp['liquidation_price']:,.1f}원  -> 수익률 {pct(comp['liquidation_return'])}")
    print(f"  합병확률 {a.merger_prob:.0%} 가중 기대수익률 : {pct(comp['expected_return'])}")
    print(f"  기대 보유기간              : {comp['expected_holding_years']:.2f}년")
    print(f"  기대 연환산수익률          : {pct(comp['expected_annualized'])}")

    be = breakeven_merger_prob(cfg, a, a.merger_exit_premium_mean)
    if be is not None:
        print(f"\n  손익분기 합병확률          : {be:.1%}  "
              f"(합병매도 프리미엄 +{a.merger_exit_premium_mean:.0%} 가정 시)")
    else:
        print("\n  손익분기 합병확률          : 해당 없음 (모든 확률에서 부호가 동일)")

    # ---------------- 민감도 ----------------
    if not args.no_sensitivity:
        probs = [0.30, 0.40, 0.50, 0.60, 0.70, 0.80]
        prems = [0.00, 0.10, 0.20, 0.30, 0.50, 0.80]
        grid = sensitivity_grid(cfg, a, probs, prems)
        print(title("민감도: 합병 성공확률 × 합병매도 프리미엄 -> 종목 기대수익률"))
        print(row([("합병확률 \\ 프리미엄", 20, "<")]
                  + [(f"+{prem:.0%}", 11, ">") for prem in prems]))
        print(hr())
        for prob, cells in zip(probs, grid):
            print(row([(f"{prob:.0%}", 20, "<")]
                      + [(pct(v, 1), 11, ">") for v in cells]))
        print(hr())
        print("  ※ 청산 케이스는 항상 공모가 기준 연 %.1f%% 이자로 계산됩니다." % (cfg.liquidation_rate * 100))

    emit_outputs(result, args)
    return 0


# ----------------------------------------------------------------------
def cmd_fetch(args) -> int:
    from .fetch import FetchError, fetch_and_save

    try:
        ds = fetch_and_save(
            args.spacs,
            args.prices,
            start_year=args.start_year,
            end_year=args.end_year,
            market=args.market,
            default_life_months=args.life_months,
            pause=args.pause,
            limit=args.limit,
        )
    except FetchError as exc:
        print(f"수집 실패: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # 네트워크 차단 등
        print(f"수집 실패 ({type(exc).__name__}): {exc}", file=sys.stderr)
        print(
            "\nKRX(data.krx.co.kr) 접근이 가능한 네트워크에서 실행해야 합니다.",
            file=sys.stderr,
        )
        return 2
    print(f"\n{ds.summary()}")
    print("\n다음 명령으로 백테스트를 실행하세요:")
    print(f"  python3 spac_backtest.py run --spacs {args.spacs} --prices {args.prices}")
    return 0


# ----------------------------------------------------------------------
def cmd_template(args) -> int:
    os.makedirs(os.path.dirname(os.path.abspath(args.spacs)) or ".", exist_ok=True)
    with open(args.spacs, "w", encoding="utf-8") as fh:
        fh.write(",".join(SPAC_FIELDS) + "\n")
        fh.write("123456,예시스팩1호,2022-03-15,2000,2025-03-15,merger,2024-08-20,3150,피합병회사\n")
        fh.write("123457,예시스팩2호,2021-06-10,2000,2024-06-10,liquidation,2024-07-30,,\n")
        fh.write("123458,예시스팩3호,2023-01-20,2000,2026-01-20,ongoing,,,\n")
    with open(args.prices, "w", encoding="utf-8") as fh:
        fh.write(",".join(PRICE_FIELDS) + "\n")
        fh.write("123456,2023-09-15,2050,2045\n")
        fh.write("123456,2024-08-20,3150,3100\n")
    print(f"양식을 생성했습니다:\n  {args.spacs}\n  {args.prices}")
    print(
        "\n컬럼 설명\n"
        "  code          종목코드\n"
        "  name          종목명\n"
        "  listing_date  상장일\n"
        "  ipo_price     공모가 (보통 2000)\n"
        "  deadline_date 존속기한 (비우면 상장일 + 36개월)\n"
        "  outcome       merger | liquidation | ongoing\n"
        "  event_date    합병=거래정지 직전 최종 거래일 / 청산=예치금 반환 기준일\n"
        "  exit_price    합병 시 최종 거래일 종가 (비우면 prices.csv 에서 조회)\n"
        "  merger_target 합병 상대 (참고용)"
    )
    return 0


# ----------------------------------------------------------------------
def cmd_verify(args) -> int:
    try:
        ds = load_dataset(args.spacs, args.prices)
    except Exception as exc:
        print(f"검증 실패: {exc}", file=sys.stderr)
        return 2
    warnings = validate(ds)
    print(f"OK — {ds.summary()}")
    if warnings:
        print(f"\n경고 {len(warnings)}건:")
        for w in warnings[:50]:
            print(f"  ! {w}")
    return 0


# ----------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="spac_backtest.py",
        description="한국 스팩(SPAC) 수익률 백테스트 — 잔존 존속기한 구간 진입 + 합병/청산 청산 전략",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "예시:\n"
            "  python3 spac_backtest.py scenario                     # 가정 기반 분석 (데이터 불필요)\n"
            "  python3 spac_backtest.py fetch                        # KRX 실데이터 수집\n"
            "  python3 spac_backtest.py run --csv out/trades.csv     # 실데이터 백테스트\n"
            "  python3 spac_backtest.py run --min-months 3 --max-months 24\n"
        ),
    )
    p.add_argument("--version", action="version", version=f"spacbt {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    # run
    pr = sub.add_parser("run", help="CSV 데이터셋으로 백테스트 실행")
    pr.add_argument("--spacs", default=DEFAULT_SPACS)
    pr.add_argument("--prices", default=DEFAULT_PRICES)
    add_strategy_args(pr)
    add_output_args(pr)
    pr.set_defaults(func=cmd_run)

    # scenario
    ps = sub.add_parser("scenario", help="가정 기반 시나리오/민감도 분석 (데이터 불필요)")
    add_strategy_args(ps)
    add_output_args(ps)
    gs = ps.add_argument_group("시나리오 가정")
    gs.add_argument("--n", type=int, default=300, help="생성할 가상 스팩 수")
    gs.add_argument("--scen-start-year", type=int, default=2015)
    gs.add_argument("--scen-end-year", type=int, default=2023)
    gs.add_argument("--ipo-price", type=float, default=2000.0)
    gs.add_argument("--merger-prob", type=float, default=0.55, help="합병 성공확률. 기본 0.55")
    gs.add_argument("--entry-premium", type=float, default=0.020,
                    help="매수 시점 주가의 공모가 대비 프리미엄. 기본 0.02")
    gs.add_argument("--entry-premium-sd", type=float, default=0.015)
    gs.add_argument("--exit-premium", type=float, default=0.30,
                    help="합병 매도 시 공모가 대비 평균 프리미엄. 기본 0.30")
    gs.add_argument("--exit-premium-sd", type=float, default=0.55)
    gs.add_argument("--merger-month", type=float, default=26.0,
                    help="합병 거래정지 평균 시점(상장 후 개월). 기본 26")
    gs.add_argument("--merger-month-sd", type=float, default=5.0)
    gs.add_argument("--liq-lag", type=int, default=2, help="존속기한 후 예치금 반환까지 개월")
    gs.add_argument("--seed", type=int, default=20240101)
    gs.add_argument("--no-sensitivity", action="store_true", help="민감도 표 생략")
    gs.add_argument("--export-dataset", default=None, metavar="PREFIX",
                    help="생성한 가상 데이터셋을 PREFIX_spacs.csv / PREFIX_prices.csv 로 저장")
    ps.set_defaults(func=cmd_scenario)

    # fetch
    pf = sub.add_parser("fetch", help="KRX에서 실데이터 수집 (pykrx 필요, 인터넷 필요)")
    pf.add_argument("--spacs", default=DEFAULT_SPACS)
    pf.add_argument("--prices", default=DEFAULT_PRICES)
    pf.add_argument("--start-year", type=int, default=2010)
    pf.add_argument("--end-year", type=int, default=None)
    pf.add_argument("--market", default="KOSDAQ")
    pf.add_argument("--life-months", type=int, default=36)
    pf.add_argument("--pause", type=float, default=0.3, help="요청 간 대기(초)")
    pf.add_argument("--limit", type=int, default=None, help="테스트용 종목 수 제한")
    pf.set_defaults(func=cmd_fetch)

    # template
    pt = sub.add_parser("template", help="직접 입력용 CSV 양식 생성")
    pt.add_argument("--spacs", default="data/spacs.template.csv")
    pt.add_argument("--prices", default="data/prices.template.csv")
    pt.set_defaults(func=cmd_template)

    # verify
    pv = sub.add_parser("verify", help="데이터셋 정합성 검증")
    pv.add_argument("--spacs", default=DEFAULT_SPACS)
    pv.add_argument("--prices", default=DEFAULT_PRICES)
    pv.set_defaults(func=cmd_verify)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ValueError as exc:
        print(f"설정 오류: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n중단됨", file=sys.stderr)
        return 130


__all__ = ["main", "build_parser"]
