"""Daily Buy / Hold / Sell picks for Vizz's real POEMS money, sized to budget and risk.

Budget: S$500 of new money a month. Most you lose on one trade: S$25 (Vizz, 23 Dec 2026).
US stocks only, because POEMS Cash Plus buys fractional US shares with no commission; SGX and
China A trade in 100-share lots, which S$500 a month mostly can't fit.

Two horizons, tested 2016-2026 on 188 liquid US stocks (daily data, 0.1% cost a trade):

WEEKS (50-day breakout), hold about 4 to 7 weeks (median 28 trading days):
  Buy:  the stock closes at its highest close of the last 50 days, is above its 200-day average,
        costs $5 or more and trades $20M+ a day; S&P 500 (SPY) is above its 200-day average.
        Buy at the next open. Lowest risk first.
  Sell: on the first close below its 50-day average, or if it falls 20% below the buy price.
  Size: S$25 / (distance to that stop), never more than S$200.
  Test: 3,805 trades, +4.5% average per trade (+0.43 of the amount risked), 40% winners,
        +3.0% better than SPY over the same days. A random pick from the same stocks made +3.7%
        in 46 days, so the edge is real but small. Lost money in 2018 and 2022.

MONTHS (12-month leaders), hold for months, checked at each month-end:
  Buy:  in the first 5 trading days of each month, the 10 stocks with the best return from 12 months ago to
        1 month ago, among those above their 200-day average, only while SPY is above its
        10-month average. Buy the ones not held yet, up to 3 a month, S$100 each.
  Sell: at a month-end, when the stock drops out of the top 25, or closes below its 200-day
        average, or SPY closes below its 10-month average (all to SGD cash). Any day, if it
        closes 25% below the buy price (that is the S$25 most-loss on S$100).
  Test: top 10 held this way made +29% a year (max fall -45%) against +27% for holding all 188
        stocks equally and +14% for SPY. These 188 are today's survivors, so all three numbers are
        too high; only the gap between them means much, and it is small.

usage: python3 pipeline/picks.py   ->  site/data/picks.json
"""
import json, os, time, urllib.request, datetime as dt
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
MAX_LOSS, WEEKS_CAP, MONTHS_SIZE, MONTHS_STOP, WEEKS_STOP_MAX = 25.0, 200.0, 100.0, 0.25, 0.20
TOP_BUY, TOP_KEEP, MONTHS_NEW = 10, 25, 3


def daily(sym, rng="2y"):
    for h in ("query2", "query1"):
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(
                f"https://{h}.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d&events=div%7Csplit",
                headers={"User-Agent": "Mozilla/5.0"}), timeout=30))["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or q["close"]
            return [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date(), c, a, v) for t, c, a, v in
                    zip(r["timestamp"], q["close"], adj, q["volume"]) if c is not None and a is not None]
        except Exception:
            time.sleep(1)
    return None


def sma(x, n): return sum(x[-n:]) / n if len(x) >= n else None


def month_ends(rows):
    out = []
    for i, r in enumerate(rows):
        if i + 1 == len(rows) or rows[i + 1][0].month != r[0].month: out.append(i)
    return out


def main():
    syms = open(os.path.join(ROOT, "daytrade", "liquid_symbols.txt")).read().split()
    extra = [t["ticker"] for t in json.load(open(os.path.join(HERE, "watchlist.json")))["tickers"]
             if not t.get("benchmark") and "-" not in t["ticker"]]
    syms = sorted(set(s for s in syms + extra if s not in ("SPY", "QQQ")))
    with ThreadPoolExecutor(8) as ex:
        data = dict(zip(syms, ex.map(daily, syms)))
    spy, fxr = daily("SPY"), daily("SGD=X", "1mo")
    if not spy: raise SystemExit("picks: SPY not reachable on Yahoo Finance")
    fx = fxr[-1][1] if fxr else 1.35
    last_day = spy[-1][0]
    data = {k: v for k, v in data.items() if v and len(v) > 260 and v[-1][0] == last_day}
    sc = [r[2] for r in spy]
    spy_200 = sc[-1] > sma(sc, 200)
    # the months tier reads the last completed month-end (the last trading day of an earlier month)
    m_idx = max(i for i in month_ends(spy) if spy[i][0].month != last_day.month or spy[i][0].year != last_day.year)
    m_date = spy[m_idx][0]
    spy_m = [spy[i][2] for i in month_ends(spy[:m_idx + 1])]
    spy_10m = spy_m[-1] > sum(spy_m[-10:]) / 10
    days_into_month = len(spy) - 1 - m_idx            # trading days since that month-end
    first_run_of_month = 1 <= days_into_month <= 5    # months Buys stand for the first 5 trading days

    # WEEKS: today's breakouts
    weeks = []
    for s, rows in data.items():
        c = [r[2] for r in rows]; raw = rows[-1][1]
        dv = sum((r[1] or 0) * (r[3] or 0) for r in rows[-20:]) / 20
        if raw < 5 or dv < 2e7 or not spy_200: continue
        if c[-1] < max(c[-50:]) or c[-1] <= sma(c, 200): continue
        m50 = sma(c, 50); risk = min(1 - m50 / c[-1], WEEKS_STOP_MAX)
        if risk <= 0.005: continue
        pos = min(MAX_LOSS / risk, WEEKS_CAP)
        weeks.append(dict(ticker=s, horizon="weeks", action="Buy", close=round(raw, 2),
                          sell_below=round(raw * m50 / c[-1], 2), stop_pct=round(risk, 4), hard_stop=round(raw * (1 - WEEKS_STOP_MAX), 2),
                          size_sgd=round(pos), shares=round(pos / fx / raw, 4), max_loss_sgd=round(pos * risk, 2),
                          hold="about 4 to 7 weeks",
                          why=f"Highest close in 50 days, above its 200-day average.",
                          sell_if=f"Sell on the first close below its 50-day average (about ${raw * m50 / c[-1]:,.2f} today, it rises over time) or 20% below your buy price."))
    weeks.sort(key=lambda x: x["stop_pct"])

    # MONTHS: leaders at the last completed month-end
    lead = []
    for s, rows in data.items():
        idx = [i for i, r in enumerate(rows) if r[0] <= m_date]
        if len(idx) < 260: continue
        mi = month_ends(rows[:idx[-1] + 1])
        if len(mi) < 13 or rows[mi[-1]][0].month != m_date.month: continue
        c = [r[2] for r in rows[:idx[-1] + 1]]
        if rows[idx[-1]][1] < 5 or c[-1] <= sma(c, 200): continue
        mom = rows[mi[-2]][2] / rows[mi[-13]][2] - 1
        lead.append(dict(ticker=s, mom=round(mom, 4), close=round(rows[idx[-1]][1], 2)))
    lead.sort(key=lambda x: -x["mom"])
    for k, x in enumerate(lead): x["rank"] = k + 1
    months = []
    if spy_10m:
        for x in lead[:TOP_BUY]:
            months.append(dict(ticker=x["ticker"], horizon="months", action="Buy" if first_run_of_month else "Leader",
                               rank=x["rank"], mom_12_1=x["mom"], close=x["close"], size_sgd=MONTHS_SIZE,
                               shares=round(MONTHS_SIZE / fx / x["close"], 4), max_loss_sgd=MAX_LOSS, hold="months, checked at each month-end",
                               why=f"Rank {x['rank']} by 12-month return ({x['mom']*100:+.0f}%), above its 200-day average.",
                               sell_if=f"Sell at a month-end close outside the top {TOP_KEEP} or below its 200-day average, or if SPY closes a month below its 10-month average. Sell any day it closes 25% below your buy price (about ${x['close']*0.75:,.2f})."))
    out = dict(as_of=str(last_day), generated=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), usd_sgd=round(fx, 4),
               budget=dict(monthly_sgd=500, max_loss_sgd=MAX_LOSS, weeks_cap_sgd=WEEKS_CAP, months_size_sgd=MONTHS_SIZE, months_new_per_month=MONTHS_NEW),
               market=dict(spy_above_200d=spy_200, spy_above_10m=spy_10m, month_end=str(m_date), months_buy_day=first_run_of_month),
               weeks=weeks[:8], months=months, leaders_keep=[x["ticker"] for x in lead[:TOP_KEEP]],
               rules=dict(
                   weeks=dict(buy="Highest close in 50 days, above the 200-day average, $5+, $20M+ a day, SPY above its 200-day average. Buy at the next open.",
                              sell="First close below the 50-day average, or 20% below the buy price.", size="S$25 / distance to stop, at most S$200.",
                              tested="2016-2026, 3,805 trades: +4.5% a trade, 40% winners, median 28 trading days; random picks +3.7% in 46 days. Small edge; lost in 2018 and 2022."),
                   months=dict(buy="First 5 trading days of each month: top 10 by 12-month return (skipping the last month), above the 200-day average, while SPY is above its 10-month average. Up to 3 new a month, S$100 each.",
                               sell=f"Month-end: outside the top {TOP_KEEP}, below the 200-day average, or SPY below its 10-month average. Any day: 25% below the buy price.",
                               size="S$100 each (S$25 at the 25% stop).",
                               tested="2016-2026: +29% a year (max fall -45%) vs +27% for all 188 stocks held equally and +14% for SPY. Survivor bias inflates all three; the edge is small."),
                   day=dict(note="Day trades stay on the paper account until the playbook has 40 paper trades and is still ahead.")))
    json.dump(out, open(os.path.join(ROOT, "site", "data", "picks.json"), "w"), indent=1, default=str)
    print(f"picks {last_day}: weeks {[w['ticker'] for w in weeks[:5]]} months {[m['ticker'] for m in months]} (SPY>200d {spy_200}, >10m {spy_10m}, buy day {first_run_of_month})")


if __name__ == "__main__":
    main()
