"""백테스트 결과 리포트 (콘솔 / CSV / JSON / Markdown)."""

from __future__ import annotations

import csv
import json
import os
import unicodedata
from datetime import date

from .engine import (
    EXIT_LABEL,
    EXIT_LIQUIDATION,
    EXIT_MERGER,
    EXIT_ONGOING,
    EXIT_WINDOW,
    BacktestResult,
    Trade,
)
from .dates import iso

RULE = "─"
WIDTH = 96


# ----------------------------------------------------------------------
# 한글(전각) 폭을 고려한 정렬 유틸
# ----------------------------------------------------------------------
def dwidth(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(text))


def pad(text: str, width: int, align: str = "<") -> str:
    text = str(text)
    gap = max(width - dwidth(text), 0)
    if align == ">":
        return " " * gap + text
    if align == "^":
        left = gap // 2
        return " " * left + text + " " * (gap - left)
    return text + " " * gap


def clip(text: str, width: int) -> str:
    """표시 폭 기준으로 자른다."""
    text = str(text)
    if dwidth(text) <= width:
        return text
    out = ""
    used = 0
    for ch in text:
        w = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        if used + w > width - 1:
            break
        out += ch
        used += w
    return out + "…"


def money(value: float) -> str:
    return f"{value:,.0f}"


def eok(value: float) -> str:
    """원 단위를 억원으로."""
    return f"{value / 100_000_000:,.2f}억"


def pct(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:+.{digits}f}%"


def hr(char: str = RULE, width: int = WIDTH) -> str:
    return char * width


def row(cells: list[tuple]) -> str:
    """(텍스트, 폭, 정렬) 셀들을 공백 한 칸으로 구분해 이어붙인다."""
    return " ".join(pad(text, width, align) for text, width, align in cells)


def title(text: str, width: int = WIDTH) -> str:
    return f"\n{hr('━', width)}\n {text}\n{hr('━', width)}"


# ----------------------------------------------------------------------
# 콘솔 리포트
# ----------------------------------------------------------------------
def render_console(result: BacktestResult, show_trades: int = 60, show_skips: int = 15) -> str:
    cfg = result.config
    out: list[str] = []
    a = out.append

    a(title("한국 스팩(SPAC) 수익률 백테스트"))
    a(" [ 전략 설정 ]")
    for line in cfg.describe():
        a(f"   {line}")
    a("")
    a(f" [ 데이터 ] {result.dataset_summary}")

    if result.n == 0:
        a("")
        a(" ⚠ 조건을 만족하는 매수 종목이 없습니다.")
        if result.skips:
            a("")
            a(" [ 제외 사유 ]")
            for s in result.skips[:show_skips]:
                a(f"   - {s.code} {s.name}: {s.reason}")
        return "\n".join(out)

    # ---------------- 개별 거래 ----------------
    a(title("종목별 매매 내역"))
    a(row([("종목명", 20, "<"), ("매수일", 10, "<"), ("매수가", 8, ">"), ("수량", 8, ">"),
           ("청산일", 10, "<"), ("청산가", 8, ">"), ("유형", 8, "<"), ("보유", 6, ">"),
           ("수익률", 9, ">")]))
    a(hr())
    shown = result.trades if show_trades <= 0 else result.trades[:show_trades]
    for t in shown:
        a(row([
            (clip(t.name or t.code, 20), 20, "<"),
            (iso(t.entry_date), 10, "<"),
            (f"{t.entry_price:,.0f}", 8, ">"),
            (f"{t.shares:,}", 8, ">"),
            (iso(t.exit_date), 10, "<"),
            (f"{t.exit_price:,.0f}", 8, ">"),
            (EXIT_LABEL.get(t.exit_kind, t.exit_kind), 8, "<"),
            (f"{t.holding_days}일", 6, ">"),
            (pct(t.ret), 9, ">"),
        ]))
    if show_trades > 0 and result.n > show_trades:
        a(f"   ... 외 {result.n - show_trades}종목 (전체는 --csv 로 저장)")

    # ---------------- 요약 ----------------
    a(title("종합 성과"))
    n_m, n_l = result.count(EXIT_MERGER), result.count(EXIT_LIQUIDATION)
    n_w, n_o = result.count(EXIT_WINDOW), result.count(EXIT_ONGOING)
    peak_cap, peak_date, peak_cnt = result.peak_capital()
    xirr = result.xirr()

    rows = [
        ("매수 종목 수", f"{result.n:,}종목"),
        (
            "  └ 청산 유형",
            f"합병매도 {n_m} / 청산반환 {n_l}"
            + (f" / 구간이탈 {n_w}" if n_w else "")
            + (f" / 보유중 {n_o}" if n_o else ""),
        ),
        ("총 투자원금", f"{money(result.total_cost)}원  ({eok(result.total_cost)})"),
        ("총 회수금액", f"{money(result.total_proceeds)}원  ({eok(result.total_proceeds)})"),
        ("총 손익", f"{money(result.total_pnl)}원  ({eok(result.total_pnl)})"),
        ("누적 수익률", pct(result.total_return)),
        ("", ""),
        ("연환산 수익률(XIRR)", pct(xirr) if xirr is not None else "n/a"),
        ("종목 평균 수익률", pct(result.avg_return)),
        ("종목 중위 수익률", pct(result.median_return)),
        ("종목 평균 연환산", pct(result.avg_cagr)),
        ("수익률 표준편차", f"{result.stdev_return * 100:.2f}%p"),
        ("샤프지수(rf=%.1f%%)" % (cfg.risk_free_rate * 100), f"{result.sharpe:.2f}"),
        ("승률", f"{result.win_rate:.1%}  ({sum(1 for t in result.trades if t.is_win)}/{result.n})"),
        ("평균 보유기간", f"{result.avg_holding_days:,.0f}일 ({result.avg_holding_days / 30.4375:.1f}개월)"),
        ("", ""),
        (
            "최대 동시 투자금",
            f"{money(peak_cap)}원 ({eok(peak_cap)}) — {iso(peak_date)}, {peak_cnt}종목 동시보유",
        ),
    ]
    if result.best:
        rows.append(("최고 수익", f"{clip(result.best.name, 18)}  {pct(result.best.ret)}"))
    if result.worst:
        rows.append(("최저 수익", f"{clip(result.worst.name, 18)}  {pct(result.worst.ret)}"))

    for label, value in rows:
        if not label and not value:
            a("")
            continue
        a(f"  {pad(label, 24)}: {value}")

    # ---------------- 청산 유형별 ----------------
    a(title("청산 유형별 성과"))
    a(row([("유형", 10, "<"), ("종목수", 8, ">"), ("투자원금", 18, ">"),
           ("회수금액", 18, ">"), ("손익", 18, ">"), ("수익률", 10, ">")]))
    a(hr())
    for kind in (EXIT_MERGER, EXIT_LIQUIDATION, EXIT_WINDOW, EXIT_ONGOING):
        group = [t for t in result.trades if t.exit_kind == kind]
        if not group:
            continue
        c = sum(t.cost for t in group)
        p = sum(t.proceeds for t in group)
        a(row([(EXIT_LABEL[kind], 10, "<"), (f"{len(group)}", 8, ">"),
               (money(c), 18, ">"), (money(p), 18, ">"), (money(p - c), 18, ">"),
               (pct(p / c - 1 if c else 0), 10, ">")]))
    a(hr())
    a(row([("합계", 10, "<"), (f"{result.n}", 8, ">"),
           (money(result.total_cost), 18, ">"), (money(result.total_proceeds), 18, ">"),
           (money(result.total_pnl), 18, ">"), (pct(result.total_return), 10, ">")]))

    # ---------------- 연도별 ----------------
    years = result.by_year()
    if years:
        a(title("청산 연도별 성과"))
        a(row([("연도", 6, "<"), ("종목수", 8, ">"), ("합병", 6, ">"), ("청산", 6, ">"),
               ("투자원금", 18, ">"), ("손익", 18, ">"), ("수익률", 10, ">")]))
        a(hr())
        for y in years:
            a(row([(str(y.year), 6, "<"), (f"{y.n}", 8, ">"), (f"{y.n_merger}", 6, ">"),
                   (f"{y.n_liquidation}", 6, ">"), (money(y.cost), 18, ">"),
                   (money(y.pnl), 18, ">"), (pct(y.ret), 10, ">")]))

    # ---------------- 분포 ----------------
    a(title("수익률 분포"))
    hist = result.histogram()
    peak = max((c for _, c in hist), default=0)
    for label, cnt in hist:
        bar = "█" * int(round(cnt / peak * 46)) if peak else ""
        a(f"  {pad(label, 18)} {pad(str(cnt), 4, '>')}  {bar}")

    # ---------------- 제외 종목 ----------------
    if result.skips:
        a(title(f"매수 제외 종목 ({len(result.skips)}종목)"))
        a("  ※ 진입 윈도우 이전에 합병이 끝났거나, 시세/이벤트 데이터가 없는 경우입니다.")
        limit = result.skips if show_skips <= 0 else result.skips[:show_skips]
        for s in limit:
            a(f"   - {pad(clip(s.name or s.code, 20), 21)} {s.reason}")
        if show_skips > 0 and len(result.skips) > show_skips:
            a(f"   ... 외 {len(result.skips) - show_skips}종목")

    if result.warnings:
        a(title("경고"))
        for w in result.warnings[:20]:
            a(f"   ! {w}")

    a("")
    return "\n".join(out)


# ----------------------------------------------------------------------
# 파일 출력
# ----------------------------------------------------------------------
TRADE_CSV_FIELDS = [
    "code", "name", "entry_date", "entry_price", "shares", "cost",
    "exit_kind", "exit_date", "exit_price", "proceeds", "pnl", "return",
    "holding_days", "cagr", "ipo_price", "deadline_date",
    "months_left_at_entry", "merger_target", "note",
]


def _trade_row(t: Trade) -> dict:
    return {
        "code": t.code,
        "name": t.name,
        "entry_date": iso(t.entry_date),
        "entry_price": round(t.entry_price, 2),
        "shares": t.shares,
        "cost": round(t.cost, 0),
        "exit_kind": t.exit_kind,
        "exit_date": iso(t.exit_date),
        "exit_price": round(t.exit_price, 2),
        "proceeds": round(t.proceeds, 0),
        "pnl": round(t.pnl, 0),
        "return": round(t.ret, 6),
        "holding_days": t.holding_days,
        "cagr": round(t.cagr, 6),
        "ipo_price": t.ipo_price,
        "deadline_date": iso(t.deadline_date),
        "months_left_at_entry": round(t.months_left_at_entry, 2),
        "merger_target": t.merger_target,
        "note": t.note,
    }


def write_csv(result: BacktestResult, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=TRADE_CSV_FIELDS)
        w.writeheader()
        for t in result.trades:
            w.writerow(_trade_row(t))


def build_summary(result: BacktestResult) -> dict:
    peak_cap, peak_date, peak_cnt = result.peak_capital()
    return {
        "config": result.config.to_dict(),
        "dataset": result.dataset_summary,
        "n_trades": result.n,
        "n_merger": result.count(EXIT_MERGER),
        "n_liquidation": result.count(EXIT_LIQUIDATION),
        "n_window_exit": result.count(EXIT_WINDOW),
        "n_ongoing": result.count(EXIT_ONGOING),
        "total_cost": round(result.total_cost, 0),
        "total_proceeds": round(result.total_proceeds, 0),
        "total_pnl": round(result.total_pnl, 0),
        "total_return": round(result.total_return, 6),
        "xirr": round(result.xirr(), 6) if result.xirr() is not None else None,
        "avg_return": round(result.avg_return, 6),
        "median_return": round(result.median_return, 6),
        "avg_cagr": round(result.avg_cagr, 6),
        "stdev_return": round(result.stdev_return, 6),
        "sharpe": round(result.sharpe, 4),
        "win_rate": round(result.win_rate, 6),
        "avg_holding_days": round(result.avg_holding_days, 1),
        "peak_capital": round(peak_cap, 0),
        "peak_capital_date": iso(peak_date),
        "peak_concurrent_positions": peak_cnt,
        "by_year": [
            {
                "year": y.year,
                "n": y.n,
                "n_merger": y.n_merger,
                "n_liquidation": y.n_liquidation,
                "cost": round(y.cost, 0),
                "proceeds": round(y.proceeds, 0),
                "pnl": round(y.pnl, 0),
                "return": round(y.ret, 6),
            }
            for y in result.by_year()
        ],
        "skips": [{"code": s.code, "name": s.name, "reason": s.reason} for s in result.skips],
    }


def write_json(result: BacktestResult, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    payload = build_summary(result)
    payload["trades"] = [_trade_row(t) for t in result.trades]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)


def write_markdown(result: BacktestResult, path: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    cfg = result.config
    xirr = result.xirr()
    lines = [
        "# 한국 스팩(SPAC) 수익률 백테스트 결과",
        "",
        "## 전략 설정",
        "",
    ]
    lines += [f"- {d}" for d in cfg.describe()]
    lines += [
        "",
        "## 종합 성과",
        "",
        "| 항목 | 값 |",
        "|---|---|",
        f"| 매수 종목 수 | {result.n:,}종목 |",
        f"| 합병매도 / 청산반환 | {result.count(EXIT_MERGER)} / {result.count(EXIT_LIQUIDATION)} |",
        f"| 총 투자원금 | {money(result.total_cost)}원 |",
        f"| 총 회수금액 | {money(result.total_proceeds)}원 |",
        f"| 총 손익 | {money(result.total_pnl)}원 |",
        f"| 누적 수익률 | {pct(result.total_return)} |",
        f"| 연환산 수익률(XIRR) | {pct(xirr) if xirr is not None else 'n/a'} |",
        f"| 종목 평균 수익률 | {pct(result.avg_return)} |",
        f"| 종목 중위 수익률 | {pct(result.median_return)} |",
        f"| 승률 | {result.win_rate:.1%} |",
        f"| 평균 보유기간 | {result.avg_holding_days:,.0f}일 |",
        "",
        "## 종목별 매매 내역",
        "",
        "| 종목명 | 매수일 | 매수가 | 수량 | 청산일 | 청산가 | 유형 | 보유일 | 수익률 |",
        "|---|---|---:|---:|---|---:|---|---:|---:|",
    ]
    for t in result.trades:
        lines.append(
            f"| {t.name or t.code} | {iso(t.entry_date)} | {t.entry_price:,.0f} | {t.shares:,} | "
            f"{iso(t.exit_date)} | {t.exit_price:,.0f} | {EXIT_LABEL.get(t.exit_kind, t.exit_kind)} | "
            f"{t.holding_days} | {pct(t.ret)} |"
        )
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


__all__ = [
    "render_console",
    "write_csv",
    "write_json",
    "write_markdown",
    "build_summary",
    "pad",
    "dwidth",
    "pct",
    "money",
    "eok",
    "title",
    "hr",
    "row",
]
