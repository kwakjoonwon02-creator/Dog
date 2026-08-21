"""백테스트 전략 파라미터."""

from __future__ import annotations

from dataclasses import dataclass, asdict, field
from datetime import date

from .dates import parse_date


@dataclass
class StrategyConfig:
    """스팩 백테스트 전략 설정.

    기본값은 사용자가 요청한 전략을 그대로 표현한다.
      - 잔존 존속기한 6개월 ~ 18개월(1년 6개월) 구간의 스팩을 전부 매수
      - 종목당 1억원 정액 매수
      - 합병 시 거래정지 직전 최종 거래일 종가에 매도
      - 일반 청산 시 연 3% 이자를 적용한 예치금 회수
    """

    # ------------------------------------------------------------------
    # 유니버스 / 진입 조건
    # ------------------------------------------------------------------
    entry_max_months: int = 18
    """잔존 존속기한 상한(개월). 이 값 이하로 내려와야 매수 대상이 된다."""

    entry_min_months: int = 6
    """잔존 존속기한 하한(개월). 이 값 미만이면 신규 매수하지 않는다."""

    budget_per_spac: float = 100_000_000.0
    """종목당 매수 금액(원). 기본 1억원."""

    default_life_months: int = 36
    """존속기한이 데이터에 없을 때 가정하는 기간(상장일 + N개월)."""

    entry_mode: str = "first"
    """진입 시점 결정 방식.
    - ``first``   : 조건을 만족하는 첫 거래일에 매수 (기본)
    - ``monthly`` : 매월 첫 거래일에 스크리닝해 조건 충족 종목을 매수
    """

    entry_price_field: str = "close"
    """매수 체결가로 사용할 가격 필드 (``close`` 또는 ``open``)."""

    # ------------------------------------------------------------------
    # 청산(해산) 가정
    # ------------------------------------------------------------------
    liquidation_rate: float = 0.03
    """합병 실패 후 일반 청산 시 신탁 예치금에 적용할 연이자율. 기본 3%."""

    liquidation_compound: bool = True
    """True면 연 복리, False면 단리로 이자를 계산한다."""

    interest_from: str = "listing"
    """이자 기산일. ``listing``(상장일, 실제 스팩 구조) 또는 ``entry``(매수일)."""

    # ------------------------------------------------------------------
    # 거래비용 / 세금
    # ------------------------------------------------------------------
    fee_rate: float = 0.00015
    """편도 위탁매매 수수료율. 기본 0.015%."""

    sell_tax_rate: float = 0.0015
    """매도 시 증권거래세율(코스닥). 기본 0.15%. 청산 반환금에는 적용되지 않는다."""

    slippage_rate: float = 0.0
    """체결 슬리피지. 매수는 이만큼 비싸게, 매도는 이만큼 싸게 체결된다고 본다.
    스팩은 일평균 거래대금이 작아 1억원 단위 주문에는 실제로 영향이 있다."""

    dividend_tax_rate: float = 0.154
    """청산 이자소득에 대한 배당소득세율(지방세 포함). 기본 15.4%."""

    apply_dividend_tax: bool = False
    """True면 청산 이자에서 배당소득세를 차감한다."""

    # ------------------------------------------------------------------
    # 보유 / 종료 규칙
    # ------------------------------------------------------------------
    exit_on_window_exit: bool = False
    """True면 잔존기한이 ``entry_min_months`` 미만이 되는 시점에 강제 매도한다.
    기본(False)은 합병 또는 청산 이벤트까지 보유한다."""

    merger_floor_liquidation: bool = False
    """True면 합병 매도가의 하한을 예치금 수준으로 본다 (주식매수청구권 행사 가정)."""

    include_ongoing: bool = False
    """True면 아직 합병/청산되지 않은 진행중 스팩도 기준일 종가로 평가해 포함한다."""

    # ------------------------------------------------------------------
    # 기간 필터
    # ------------------------------------------------------------------
    start: date | None = None
    """매수일 기준 백테스트 시작일."""

    end: date | None = None
    """매수일 기준 백테스트 종료일."""

    as_of: date | None = None
    """진행중 스팩 평가 기준일. 미지정 시 데이터의 마지막 거래일."""

    risk_free_rate: float = 0.03
    """샤프지수 계산용 무위험수익률."""

    def __post_init__(self) -> None:
        self.start = parse_date(self.start)
        self.end = parse_date(self.end)
        self.as_of = parse_date(self.as_of)
        if self.entry_min_months > self.entry_max_months:
            raise ValueError(
                f"잔존기한 하한({self.entry_min_months}개월)이 "
                f"상한({self.entry_max_months}개월)보다 클 수 없습니다."
            )
        if self.entry_mode not in ("first", "monthly"):
            raise ValueError("entry_mode 는 'first' 또는 'monthly' 여야 합니다.")
        if self.entry_price_field not in ("close", "open"):
            raise ValueError("entry_price_field 는 'close' 또는 'open' 이어야 합니다.")
        if self.interest_from not in ("listing", "entry"):
            raise ValueError("interest_from 은 'listing' 또는 'entry' 여야 합니다.")

    # ------------------------------------------------------------------
    def liquidation_value(self, ipo_price: float, years: float) -> float:
        """공모가 대비 청산 시 주당 반환금(세전)."""
        if years < 0:
            years = 0.0
        if self.liquidation_compound:
            return ipo_price * (1.0 + self.liquidation_rate) ** years
        return ipo_price * (1.0 + self.liquidation_rate * years)

    def to_dict(self) -> dict:
        out = asdict(self)
        for key in ("start", "end", "as_of"):
            out[key] = out[key].isoformat() if out[key] else None
        return out

    def describe(self) -> list[str]:
        """리포트 헤더에 출력할 사람이 읽는 설정 요약."""
        interest = "복리" if self.liquidation_compound else "단리"
        basis = "상장일" if self.interest_from == "listing" else "매수일"
        lines = [
            f"진입 조건      : 잔존 존속기한 {self.entry_min_months}개월 ~ {self.entry_max_months}개월",
            f"매수 금액      : 종목당 {self.budget_per_spac:,.0f}원 (정액)",
            f"진입 시점      : {'조건 충족 첫 거래일' if self.entry_mode == 'first' else '매월 첫 거래일 스크리닝'}",
            f"합병 시 매도   : 거래정지 직전 최종 거래일 {self.entry_price_field}가",
            f"일반 청산      : 공모가 기준 연 {self.liquidation_rate:.2%} {interest} ({basis} 기산)",
            f"거래비용       : 수수료 {self.fee_rate:.4%}(편도) / 매도 거래세 {self.sell_tax_rate:.3%}"
            + (f" / 슬리피지 {self.slippage_rate:.3%}" if self.slippage_rate else ""),
            f"청산 이자과세  : {'적용 (' + format(self.dividend_tax_rate, '.1%') + ')' if self.apply_dividend_tax else '미적용(세전)'}",
            f"보유 종료      : {'잔존 ' + str(self.entry_min_months) + '개월 시점 강제매도' if self.exit_on_window_exit else '합병/청산 이벤트까지 보유'}",
        ]
        if self.start or self.end:
            lines.append(
                f"기간 필터      : {self.start or '전체'} ~ {self.end or '전체'} (매수일 기준)"
            )
        return lines


__all__ = ["StrategyConfig"]
