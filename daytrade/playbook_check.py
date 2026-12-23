#!/usr/bin/env python3
"""Day trading playbook check (educational, paper trading).

Applies the playbook rules to live 5-minute Yahoo bars and prints, for today's
US session, which stocks are a Buy now, which to watch, and the sell plan.

Rules (tested on 59 sessions, 25 Sep - 18 Dec 2026, 188 liquid US stocks):
  Buy  : SPY above its 9:30 open; price $5-$375; first 5-min candle green;
         first 5-min volume >= 2x its 14-day average; a completed 5-min bar
         closes above the first candle's high before 11:00 AM New York.
  Stop : midpoint of the first 5-min candle.
  Sell part: half at +1R, then stop to the buy price.
  Sell : the rest at +2R or 11:55 AM New York, whichever first.
  Size : shares = floor(min($8 / risk per share, $375 / price)); one at a time, max 2 a day.

usage: python3 -I playbook_check.py [--symbols A,B,...] [--file liquid_symbols.txt] [--json]
"""
import argparse, json, math, sys, time, urllib.request, datetime as dt
from zoneinfo import ZoneInfo
NY = ZoneInfo("America/New_York"); SG = ZoneInfo("Asia/Singapore")
MAX_LOSS, MAX_POS, RV_MIN, LAST_BUY, SELL_BY = 8.0, 375.0, 2.0, dt.time(11, 0), dt.time(11, 55)

def chart(sym, rng="1mo"):
    for host in ("query2", "query1"):
        try:
            req = urllib.request.Request(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?interval=5m&range={rng}&includePrePost=false", headers={"User-Agent": "Mozilla/5.0"})
            r = json.load(urllib.request.urlopen(req, timeout=20))["chart"]["result"][0]
            q = r["indicators"]["quote"][0]; rows = []
            for i, ts in enumerate(r.get("timestamp") or []):
                if None in (q["open"][i], q["high"][i], q["low"][i], q["close"][i]): continue
                rows.append((dt.datetime.fromtimestamp(ts, NY), q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i] or 0))
            return rows
        except Exception:
            time.sleep(1)
    return None

def by_day(rows):
    d = {}
    for r in rows:
        if dt.time(9, 30) <= r[0].time() < dt.time(16, 0): d.setdefault(r[0].date(), []).append(r)
    return d

def sg(t): return t.astimezone(SG).strftime("%-I:%M %p")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--symbols"); ap.add_argument("--file"); ap.add_argument("--json", action="store_true"); ap.add_argument("--now", help='pretend New York time, "YYYY-MM-DD HH:MM" (replay a past session)')
    a = ap.parse_args()
    syms = a.symbols.split(",") if a.symbols else open(a.file).read().split() if a.file else []
    if not syms: sys.exit("give --symbols or --file")
    now = dt.datetime.strptime(a.now, "%Y-%m-%d %H:%M").replace(tzinfo=NY) if a.now else dt.datetime.now(NY)
    spy = chart("SPY", "1d" if not a.now else "1mo")
    if not spy: sys.exit("Could not reach Yahoo Finance (query1/query2.finance.yahoo.com).")
    sd = by_day(spy); today = now.date() if now.date() in sd else max(sd); s = [r for r in sd[today] if r[0] + dt.timedelta(minutes=5) <= now] or sd[today][:1]
    if today != now.date(): print(f"No US session today yet (latest data {today})."); return
    spy_open, spy_last = s[0][1], s[-1][4]
    out = {"as_of_ny": s[-1][0].strftime("%Y-%m-%d %H:%M"), "spy_open": spy_open, "spy_last": spy_last,
           "market_ok": spy_last > spy_open, "buy": [], "watch": [], "skipped_fetch": []}
    for sym in syms:
        if sym in ("SPY", "QQQ"): continue
        rows = chart(sym)
        if not rows: out["skipped_fetch"].append(sym); continue
        d = by_day(rows)
        if today not in d: continue
        d[today] = [b for b in d[today] if b[0] + dt.timedelta(minutes=5) <= now]
        if len(d[today]) < 2: continue
        hist = [v[0][5] for k, v in sorted(d.items()) if k < today and v][-14:]
        if len(hist) < 10: continue
        first = d[today][0]; o, hi, lo, c, vol = first[1], first[2], first[3], first[4], first[5]
        rv = vol / (sum(hist) / len(hist)) if sum(hist) else 0
        if not (5 <= c <= MAX_POS and c > o and rv >= RV_MIN): continue
        mid = round((hi + lo) / 2, 2)
        done = [b for b in d[today][1:] if (b[0] + dt.timedelta(minutes=5)) <= now]
        hit = next((b for b in done if b[4] > hi and (b[0] + dt.timedelta(minutes=5)).time() <= LAST_BUY), None)
        last = d[today][-1][4]
        item = {"symbol": sym, "rel_volume": round(rv, 1), "first_high": round(hi, 2), "stop": mid, "last": round(last, 2)}
        if hit:
            buy = hit[4]; risk = buy - mid
            if risk <= 0.001 * buy: continue
            sh = math.floor(min(MAX_LOSS / risk, MAX_POS / buy))
            t_close = hit[0] + dt.timedelta(minutes=5)
            item.update(breakout_ny=t_close.strftime("%-I:%M %p"), breakout_sgt=sg(t_close), buy_price=round(buy, 2),
                        risk_per_share=round(risk, 2), shares=sh, max_loss=round(sh * risk, 2),
                        sell_part_at=round(buy + risk, 2), target=round(buy + 2 * risk, 2),
                        still_buyable=(last < buy + risk and last > mid and now.time() < LAST_BUY))
            out["buy"].append(item)
        elif now.time() < LAST_BUY:
            out["watch"].append(item)
    out["buy"].sort(key=lambda x: (dt.datetime.strptime(x["breakout_ny"], "%I:%M %p").time(), -x["rel_volume"]))
    n = 0
    for b in out["buy"]:
        b["pick"] = bool(out["market_ok"] and b["still_buyable"] and n < 1); n += b["pick"]
    out["watch"].sort(key=lambda x: -x["rel_volume"])
    if a.json: print(json.dumps(out, indent=1)); return
    print(f"Data to {out['as_of_ny']} New York. SPY {spy_last:.2f} vs open {spy_open:.2f}: " + ("market up, trading allowed." if out["market_ok"] else "market DOWN, no trades today."))
    for b in out["buy"]:
        tag = "Buy" if b["pick"] else ("Also qualified (only after your first trade is sold)" if out["market_ok"] and b["still_buyable"] else "Too late, skip")
        print(f"{tag}: {b['symbol']} broke out {b['breakout_ny']} NY ({b['breakout_sgt']} SGT) at ${b['buy_price']}, last ${b['last']}. "
              f"{b['shares']} share{"s" if b["shares"] != 1 else ""}, stop ${b['stop']} (max loss ${b['max_loss']}), Sell part ${b['sell_part_at']}, Sell rest ${b['target']} or 11:55 AM NY. Volume {b['rel_volume']}x.")
    for w in out["watch"]:
        print(f"Watch: {w['symbol']} Buy if a 5-min candle closes above ${w['first_high']} before 11:00 AM NY; stop ${w['stop']}; last ${w['last']}; volume {w['rel_volume']}x.")
    if out["skipped_fetch"]: print(f"Could not fetch {len(out['skipped_fetch'])} symbols.")

if __name__ == "__main__": main()
