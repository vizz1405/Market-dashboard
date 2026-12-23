# Day trading playbook (paper account, educational)

`playbook_check.py` applies the playbook rules to live 5-minute Yahoo bars:

    python3 -I daytrade/playbook_check.py --file daytrade/liquid_symbols.txt
    python3 -I daytrade/playbook_check.py --symbols WFC,COP --now "2026-12-18 10:05"   # replay

Rules: SPY above its open; $5-$375; first 5-minute candle green with volume >= 2x its
14-day average; Buy when a 5-minute bar closes above that candle's high before 11:00 AM
New York. Stop at the candle's midpoint. Sell part (half) at +1R and move the stop to the
buy price; Sell the rest at +2R or 11:55 AM New York. One trade at a time, max 2 a day,
$8 max loss, $375 max position.

`backtest/` holds the 59-session test (25 Sep to 18 Dec 2026, 188 stocks) behind the rules.
