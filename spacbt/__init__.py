"""
spacbt — 한국형 스팩(SPAC) 수익률 백테스트 엔진.

전략
----
잔존 존속기한이 `entry_max_months`(기본 18개월) ~ `entry_min_months`(기본 6개월)
구간에 들어온 모든 스팩을 종목당 정액(기본 1억원) 매수하고,

  * 합병 성공  -> 합병에 따른 거래정지 직전 최종 거래일 종가에 전량 매도
  * 합병 실패  -> 해산/청산. 신탁 예치금(공모가 + 연 3% 이자)을 반환받음

한 결과를 집계한다.
"""

__version__ = "1.0.0"

from .config import StrategyConfig
from .dataset import Spac, PriceBook, Dataset, load_dataset
from .engine import Backtester, Trade, BacktestResult

__all__ = [
    "StrategyConfig",
    "Spac",
    "PriceBook",
    "Dataset",
    "load_dataset",
    "Backtester",
    "Trade",
    "BacktestResult",
    "__version__",
]
