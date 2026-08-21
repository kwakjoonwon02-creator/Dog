#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
한국 스팩(SPAC) 수익률 백테스트 — 실행 진입점.

전략
    잔존 존속기한이 6개월 ~ 1년 6개월 구간에 들어온 모든 스팩을
    종목당 1억원씩 매수한 뒤,
      · 합병 성공 -> 거래정지 직전 최종 거래일 종가에 매도
      · 합병 실패 -> 해산/청산, 공모가 + 연 3% 이자를 반환받음
    한 결과를 집계한다.

사용법
    python3 spac_backtest.py scenario     # 가정 기반 분석 (인터넷/데이터 불필요)
    python3 spac_backtest.py fetch        # KRX 실데이터 수집 (pykrx 필요)
    python3 spac_backtest.py run          # 실데이터 백테스트
    python3 spac_backtest.py --help
"""

import sys

from spacbt.cli import main

if __name__ == "__main__":
    sys.exit(main())
