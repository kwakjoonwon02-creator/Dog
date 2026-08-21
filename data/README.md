# data/

## `example_synthetic_*.csv`

`run` 명령을 바로 시험해 볼 수 있도록 넣어둔 **가상 데이터**입니다.
실제 시장 데이터가 아니며, 다음 명령으로 언제든 재생성됩니다.

```bash
python3 spac_backtest.py scenario --n 10 --seed 42 --export-dataset data/example_synthetic
python3 spac_backtest.py run --spacs data/example_synthetic_spacs.csv \
                             --prices data/example_synthetic_prices.csv
```

## `spacs.csv` / `prices.csv`

`fetch` 명령이 KRX에서 수집한 **실데이터**가 저장되는 위치입니다.
용량이 크고 재생성 가능하므로 git 에서 제외되어 있습니다.

```bash
pip install pykrx pandas
python3 spac_backtest.py fetch
```
