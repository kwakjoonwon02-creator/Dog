"""
KRX 실데이터 수집 파이프라인 (pykrx 기반).

인터넷에서 data.krx.co.kr 에 접근 가능한 환경에서 실행해야 한다.

핵심 아이디어 — 생존편향(survivorship bias) 제거
------------------------------------------------
현재 상장 종목만 훑으면 이미 사라진 스팩이 통째로 빠져 결과가 왜곡된다.
그래서 **과거 각 시점의 종목 목록과 그때의 종목명**을 월 단위로 훑어
'한 번이라도 이름에 스팩이 들어갔던 모든 종목코드'를 모은다.

한국 스팩은 합병 시 **스팩이 존속법인**으로 남기 때문에 종목코드는 유지되고
이름만 피합병법인 이름으로 바뀐다. 이 성질을 이용해 결과를 판정한다.

  * 스팩 이름 -> 다른 이름으로 변경 + 계속 상장  => 합병 성공 (merger)
  * 스팩 이름인 채로 상장폐지                     => 해산/청산 (liquidation)
  * 아직 스팩 이름으로 상장 중                    => 진행중 (ongoing)
"""

from __future__ import annotations

import sys
import time
from datetime import date, datetime, timedelta

from .dataset import (
    Dataset,
    OUTCOME_LIQUIDATION,
    OUTCOME_MERGER,
    OUTCOME_ONGOING,
    PriceBook,
    Spac,
    save_prices,
    save_spacs,
)
from .dates import add_months, iso, month_starts

SPAC_KEYWORD = "스팩"
IPO_PRICE_CANDIDATES = (2000.0, 10000.0)
HALT_GAP_DAYS = 10
"""합병 거래정지로 간주할 최소 거래 공백(영업일 기준 근사)."""


class FetchError(RuntimeError):
    pass


def _require_pykrx():
    try:
        from pykrx import stock  # noqa: F401
    except ImportError as exc:
        raise FetchError(
            "pykrx 가 설치되어 있지 않습니다.\n"
            "    pip install pykrx pandas\n"
            "설치 후 다시 실행하세요."
        ) from exc
    from pykrx import stock

    return stock


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _ymd(d: date) -> str:
    return d.strftime("%Y%m%d")


def _month_ranges(start: date, end: date):
    for ms in month_starts(start, end):
        me = add_months(ms, 1) - timedelta(days=1)
        yield ms, min(me, end)


# ----------------------------------------------------------------------
def discover_spacs(
    start_year: int = 2010,
    end_year: int | None = None,
    market: str = "KOSDAQ",
    pause: float = 0.3,
) -> dict[str, list[tuple[date, str]]]:
    """월 단위로 (종목코드 -> [(월, 그 시점 종목명)]) 이력을 만든다."""
    stock = _require_pykrx()
    today = date.today()
    end_year = end_year or today.year
    start = date(start_year, 1, 1)
    end = min(date(end_year, 12, 31), today)

    history: dict[str, list[tuple[date, str]]] = {}
    months = list(_month_ranges(start, end))
    _log(f"[1/3] 종목명 이력 수집: {len(months)}개월 ({market})")

    for i, (ms, me) in enumerate(months, 1):
        try:
            df = stock.get_market_price_change_by_ticker(_ymd(ms), _ymd(me), market=market)
        except Exception as exc:  # 휴장월 등
            _log(f"      {ms:%Y-%m} 조회 실패({type(exc).__name__}) — 건너뜀")
            time.sleep(pause)
            continue
        if df is None or len(df) == 0:
            time.sleep(pause)
            continue
        name_col = "종목명" if "종목명" in df.columns else df.columns[0]
        for ticker, row in df.iterrows():
            name = str(row[name_col]).strip()
            history.setdefault(str(ticker).zfill(6), []).append((ms, name))
        if i % 12 == 0:
            spac_now = sum(
                1 for h in history.values() if any(SPAC_KEYWORD in n for _, n in h)
            )
            _log(f"      {ms:%Y-%m} 까지 처리 — 스팩 후보 {spac_now}종목")
        time.sleep(pause)

    return history


def _classify(name_hist: list[tuple[date, str]]) -> tuple[str, str, date, str]:
    """(결과유형, 스팩명, 마지막 스팩 시점, 변경후 이름)."""
    spac_months = [(m, n) for m, n in name_hist if SPAC_KEYWORD in n]
    last_spac_month, spac_name = spac_months[-1]
    later = [(m, n) for m, n in name_hist if m > last_spac_month]
    if later:
        after_name = later[0][1]
        return OUTCOME_MERGER, spac_name, last_spac_month, after_name
    return OUTCOME_ONGOING, spac_name, last_spac_month, ""


def _infer_ipo_price(closes: list[float]) -> float:
    """초기 주가 수준으로 공모가(2,000원 vs 10,000원)를 추정한다."""
    if not closes:
        return IPO_PRICE_CANDIDATES[0]
    sample = sorted(closes[: min(len(closes), 240)])
    low = sample[max(len(sample) // 20, 0)]  # 5분위 수준
    best = min(IPO_PRICE_CANDIDATES, key=lambda c: abs(low - c))
    return best


def _find_halt_date(days: list[date]) -> date | None:
    """마지막 구간에서 거래 공백(합병 거래정지)이 시작되기 직전 거래일."""
    if len(days) < 2:
        return None
    for i in range(len(days) - 1, 0, -1):
        gap = (days[i] - days[i - 1]).days
        if gap >= HALT_GAP_DAYS * 7 / 5:  # 영업일 -> 달력일 근사
            return days[i - 1]
    return None


def fetch_dataset(
    start_year: int = 2010,
    end_year: int | None = None,
    market: str = "KOSDAQ",
    default_life_months: int = 36,
    pause: float = 0.3,
    limit: int | None = None,
) -> tuple[Dataset, list[str]]:
    """스팩 마스터 + 일별 시세를 수집해 Dataset 으로 반환한다."""
    stock = _require_pykrx()
    history = discover_spacs(start_year, end_year, market, pause)

    candidates = {
        code: hist
        for code, hist in history.items()
        if any(SPAC_KEYWORD in n for _, n in hist)
    }
    if not candidates:
        raise FetchError("스팩으로 판별된 종목이 없습니다. 수집 기간/시장을 확인하세요.")

    latest_month = max(m for hist in history.values() for m, _ in hist)
    _log(f"[2/3] 스팩 후보 {len(candidates)}종목 확정 — 시세 수집 시작")

    notes: list[str] = []
    spacs: list[Spac] = []
    book = PriceBook()
    today = date.today()

    items = sorted(candidates.items())
    if limit:
        items = items[:limit]

    for idx, (code, hist) in enumerate(items, 1):
        hist.sort(key=lambda x: x[0])
        outcome, spac_name, last_spac_month, after_name = _classify(hist)

        first_month = min(m for m, n in hist if SPAC_KEYWORD in n)
        frm = _ymd(add_months(first_month, -1))
        to = _ymd(min(add_months(last_spac_month, 6), today))

        try:
            ohlcv = stock.get_market_ohlcv_by_date(frm, to, code)
        except Exception as exc:
            notes.append(f"[{code} {spac_name}] 시세 조회 실패: {type(exc).__name__}")
            time.sleep(pause)
            continue
        if ohlcv is None or len(ohlcv) == 0:
            notes.append(f"[{code} {spac_name}] 시세 없음")
            time.sleep(pause)
            continue

        days: list[date] = []
        closes: list[float] = []
        opens: list[float] = []
        for ts, row in ohlcv.iterrows():
            d = ts.date() if hasattr(ts, "date") else datetime.strptime(str(ts)[:10], "%Y-%m-%d").date()
            close = float(row.get("종가", 0) or 0)
            if close <= 0:
                continue  # 거래정지일
            days.append(d)
            closes.append(close)
            opens.append(float(row.get("시가", close) or close))

        if not days:
            notes.append(f"[{code} {spac_name}] 유효 시세 없음")
            time.sleep(pause)
            continue

        for d, c, o in zip(days, closes, opens):
            book.add(code, d, c, o)

        listing_date = days[0]
        ipo_price = _infer_ipo_price(closes)

        # ---- 이벤트 일자 판정 --------------------------------------
        if outcome == OUTCOME_MERGER:
            halt = _find_halt_date(days)
            event_date = halt or days[-1]
            note = f"합병(사명변경: {spac_name} -> {after_name})"
        elif last_spac_month >= add_months(latest_month, -2):
            outcome = OUTCOME_ONGOING
            event_date = None
            note = "진행중"
        else:
            outcome = OUTCOME_LIQUIDATION
            event_date = days[-1]
            note = "해산/청산(상장폐지)"

        spacs.append(
            Spac(
                code=code,
                name=spac_name,
                listing_date=listing_date,
                ipo_price=ipo_price,
                deadline_date=add_months(listing_date, default_life_months),
                outcome=outcome,
                event_date=event_date,
                exit_price=None,
                merger_target=after_name,
            )
        )
        if idx % 25 == 0:
            _log(f"      {idx}/{len(items)} 종목 처리 — {code} {spac_name} [{note}]")
        time.sleep(pause)

    _log(f"[3/3] 완료 — 스팩 {len(spacs)}종목, 시세 {len(book):,}행")
    notes.append(
        f"존속기한은 상장일 + {default_life_months}개월로 가정했습니다. "
        "정확한 값은 각 스팩 정관/증권신고서를 확인해 spacs.csv 의 deadline_date 를 수정하세요."
    )
    notes.append(
        "공모가는 초기 주가 수준으로 추정했습니다. 이례적인 스팩은 ipo_price 를 직접 확인하세요."
    )
    ds = Dataset(spacs=spacs, prices=book, source=f"pykrx {market} {start_year}~{end_year or today.year}")
    return ds, notes


def fetch_and_save(
    spacs_path: str,
    prices_path: str,
    **kwargs,
) -> Dataset:
    ds, notes = fetch_dataset(**kwargs)
    save_spacs(ds.spacs, spacs_path)
    save_prices(ds.prices, prices_path)
    _log(f"\n저장 완료:\n  {spacs_path}\n  {prices_path}")
    if notes:
        _log("\n[확인 필요]")
        for n in notes:
            _log(f"  - {n}")
    return ds


__all__ = ["fetch_dataset", "fetch_and_save", "discover_spacs", "FetchError", "SPAC_KEYWORD"]
