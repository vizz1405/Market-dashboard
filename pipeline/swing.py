"""Swing picks (weeks to months), from the trader-scanner bull-flag rule.

Rule (trader-scanner): up more than 10% over the 10 sessions before the last 5, then the last 5 closes
inside a 5% range. Filters: price >= $5, 20-day average volume >= 1M shares.

Plan (tested 2016-2026 on the 188 liquid US stocks, daily data, see swing/README.md):
  Buy at the next open. Sell everything if it falls 15% below the buy price.
  Otherwise Sell after 60 trading days (about 3 months).
  Test: 6,706 signals, average +5.5% per trade, half winners, vs +5.3% for a random stock held 3 months
  with no stop. The edge is small; the stop mainly cuts the worst outcomes (5% worst: -16% vs -31%).

Each morning this script: finds today's bull flags, records them as ideas, fills yesterday's ideas at
today's open, and marks ideas that hit the stop or ran out of time. Output: site/data/swing.json.
usage: python3 pipeline/swing.py
"""
import csv, json, os, sys, time, urllib.request, datetime as dt
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
SW = os.path.join(ROOT, "swing"); os.makedirs(SW, exist_ok=True)
STOP, HOLD, MAX_NEW = 0.15, 60, 5
FIELDS = ["signal_date", "symbol", "signal_close", "flag_low", "buy_date", "buy", "stop", "sell_by", "status", "sell_date", "sell", "ret", "last", "last_date"]


def daily(sym):
    for h in ("query2", "query1"):
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(
                f"https://{h}.finance.yahoo.com/v8/finance/chart/{sym}?range=1y&interval=1d&events=div%7Csplit", headers={"User-Agent": "Mozilla/5.0"}), timeout=30))["chart"]["result"][0]
            q = r["indicators"]["quote"][0]
            rows = [(dt.datetime.utcfromtimestamp(t).date(), o, hi, lo, c, v) for t, o, hi, lo, c, v in
                    zip(r["timestamp"], q["open"], q["high"], q["low"], q["close"], q["volume"]) if None not in (o, hi, lo, c)]
            return rows
        except Exception:
            time.sleep(1)
    return None


def main():
    syms = open(os.path.join(ROOT, "daytrade", "liquid_symbols.txt")).read().split()
    extra = [t["ticker"] for t in json.load(open(os.path.join(HERE, "watchlist.json")))["tickers"] if not t["benchmark"]]
    syms = sorted(set(s for s in syms + extra if s not in ("SPY", "QQQ")))
    with ThreadPoolExecutor(8) as ex:
        data = dict(zip(syms, ex.map(daily, syms)))
    data = {k: v for k, v in data.items() if v and len(v) > 30}
    last_day = max(v[-1][0] for v in data.values())
    # 1. today's signals
    sig = []
    for s, rows in data.items():
        if rows[-1][0] != last_day:
            continue
        c = [r[4] for r in rows]
        vol20 = sum(r[5] or 0 for r in rows[-20:]) / 20
        if c[-1] < 5 or vol20 < 1e6:
            continue
        up = c[-6] / c[-16] - 1
        rng = max(c[-5:]) / min(c[-5:]) - 1
        if up > 0.10 and rng < 0.05:
            sig.append(dict(symbol=s, close=round(c[-1], 2), run_up=round(up, 4), range5=round(rng, 4), flag_low=round(min(r[3] for r in rows[-5:]), 2),
                            dollar_vol=vol20 * c[-1], ma50=round(sum(c[-50:]) / 50, 2)))
    sig.sort(key=lambda x: -x["dollar_vol"])
    # 2. ledger
    path = os.path.join(SW, "ideas.csv")
    led = list(csv.DictReader(open(path))) if os.path.exists(path) else []
    have = {(r["signal_date"], r["symbol"]) for r in led}
    open_syms = {r["symbol"] for r in led if r["status"] in ("pending", "holding")}
    for x in sig[:MAX_NEW]:
        if (str(last_day), x["symbol"]) not in have and x["symbol"] not in open_syms:
            led.append(dict(signal_date=str(last_day), symbol=x["symbol"], signal_close=x["close"], flag_low=x["flag_low"], status="pending"))
    for r in led:
        rows = data.get(r["symbol"])
        if not rows or r["status"] in ("sold",):
            continue
        after = [x for x in rows if x[0] > dt.date.fromisoformat(r["signal_date"])]
        r["last"], r["last_date"] = round(rows[-1][4], 2), str(rows[-1][0])
        if not after:
            continue
        if r["status"] == "pending":
            b = after[0]
            r.update(buy_date=str(b[0]), buy=round(b[1], 2), stop=round(b[1] * (1 - STOP), 2), status="holding")
        buy, stop = float(r["buy"]), float(r["stop"])
        held = [x for x in rows if x[0] >= dt.date.fromisoformat(r["buy_date"])]
        for k, x in enumerate(held):
            if x[3] <= stop:
                r.update(status="sold", sell_date=str(x[0]), sell=round(min(stop, x[1]), 2), how="stop"); break
            if k >= HOLD:
                r.update(status="sold", sell_date=str(x[0]), sell=round(x[4], 2), how="time"); break
        if len(held) <= HOLD:
            # estimated sell-by date: 60 trading days ~ 87 calendar days
            r["sell_by"] = str(dt.date.fromisoformat(r["buy_date"]) + dt.timedelta(days=87))
        r["ret"] = round((float(r["sell"]) if r["status"] == "sold" else float(r["last"])) / buy - 1, 4)
        r["days_held"] = len(held) - 1
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS + ["how", "days_held"], extrasaction="ignore"); w.writeheader(); w.writerows(led)
    out = dict(as_of=str(last_day), rule=dict(stop=STOP, hold_days=HOLD), signals=sig[:12],
               new=[x["symbol"] for x in sig[:MAX_NEW]], ideas=list(reversed(led))[:80],
               test=dict(signals=6706, avg=0.055, median=-0.001, win=0.50, worst5=-0.157, baseline_avg=0.053, years="2016-2026"))
    json.dump(out, open(os.path.join(ROOT, "site", "data", "swing.json"), "w"), default=str)
    print(last_day, len(sig), "flags:", [x["symbol"] for x in sig[:MAX_NEW]])


if __name__ == "__main__":
    main()
