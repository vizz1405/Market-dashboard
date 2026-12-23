# Backtests behind pipeline/picks.py

Run in order from an empty folder: `fetch_daily.py symbols.txt` (12 years of Yahoo daily bars into d/),
`load_daily.py`, then `backtest_swing.py` (bull flag, 50-day breakout, RSI(2) dips, random baseline) and
`backtest_months.py` (12-month leaders vs SPY and an equal-weight basket). Universe: daytrade/liquid_symbols.txt
plus the watchlist. These are today's survivors, so absolute returns are too high.
