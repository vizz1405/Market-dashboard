"""Day trading paper account (educational).

Applies the playbook rules (pipeline/playbook_check.py, unchanged) to Yahoo 5-minute bars,
simulates the paper trades for a session, keeps the ledger and writes the dashboard data.

Rules: SPY above its 9:30 open at the buy; price $5 to the position cap; first 5-min candle green;
first 5-min volume >= 2x its 14-day average; Buy on a 5-min close above the first candle's high
before 11:00 New York. Stop = first candle midpoint. Sell part (half) at +1R, then stop to the buy
price. Sell the rest at +2R or 11:55 New York. One trade at a time, max 2 a day; stop for the day
after 2 losing trades or once down the daily limit. Cost 0.03% each way.

Sizing follows the capital in daytrade/capital.csv, in the playbook's proportions for $500:
max loss per trade 1.6% ($8), position cap 75% ($375), daily stop 10% ($50).

usage: python3 pipeline/daytrade_engine.py [--date YYYY-MM-DD] [--now "YYYY-MM-DD HH:MM"] [--summary-only] [--dry]
"""
import argparse, csv, json, math, os, sys, datetime as dt
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from playbook_check import chart, by_day, RV_MIN, LAST_BUY, SELL_BY  # noqa: E402  (same data and constants as the playbook)

NY, SG = ZoneInfo("America/New_York"), ZoneInfo("Asia/Singapore")
DT = os.path.join(ROOT, "daytrade")
OUT = os.path.join(ROOT, "site", "data", "daytrade")
COST = 0.0003
LOSS_PCT, POS_PCT, DAY_PCT = 8 / 500, 375 / 500, 50 / 500
FIELDS = ["date", "n", "symbol", "shares", "buy_time_ny", "buy", "stop", "sell_part_at", "target", "risk",
          "sell_part_time_ny", "sell_time_ny", "sell_price", "how", "pnl", "r", "status", "capital"]


def capital_on(day):
    rows = list(csv.DictReader(open(os.path.join(DT, "capital.csv"))))
    rows = [r for r in rows if r.get("date") and r.get("capital")]
    rows.sort(key=lambda r: r["date"])
    cap = float(rows[0]["capital"]) if rows else 500.0
    for r in rows:
        if r["date"] <= str(day):
            cap = float(r["capital"])
    return cap, rows


def limits(cap):
    return dict(capital=cap, max_loss=round(cap * LOSS_PCT, 2), pos_cap=round(cap * POS_PCT, 2), day_stop=round(cap * DAY_PCT, 2))


def t5(b):
    return b[0] + dt.timedelta(minutes=5)


def hm(t):
    return t.strftime("%-I:%M %p")


def sgt(t):
    return t.astimezone(SG).strftime("%-I:%M %p")


def session(day, now, lim, symbols):
    """Everything the playbook says about one session, up to `now`."""
    spy = by_day(chart("SPY") or []).get(day)
    if not spy:
        return None
    spy = [b for b in spy if t5(b) <= now]
    if not spy:
        return dict(phase="pre", spy=None, signals=[], watch=[], quotes={})
    spy_open = spy[0][1]
    spy_at = {t5(b): b[4] for b in spy}

    def one(sym):
        rows = chart(sym)
        return sym, rows

    with ThreadPoolExecutor(8) as ex:
        data = dict(ex.map(one, [s for s in symbols if s not in ("SPY", "QQQ")]))
    signals, watch, bars, skipped = [], [], {}, []
    for sym, rows in data.items():
        if not rows:
            skipped.append(sym); continue
        d = by_day(rows)
        if day not in d:
            continue
        today = [b for b in d[day] if t5(b) <= now]
        if not today:
            continue
        hist = [v[0][5] for k, v in sorted(d.items()) if k < day and v][-14:]
        if len(hist) < 10:
            continue
        o, hi, lo, c, vol = today[0][1:6]
        rv = vol / (sum(hist) / len(hist)) if sum(hist) else 0
        if not (5 <= c <= lim["pos_cap"] and c > o and rv >= RV_MIN):
            continue
        mid = round((hi + lo) / 2, 2)
        bars[sym] = today
        hit = next((b for b in today[1:] if b[4] > hi and t5(b).time() <= LAST_BUY), None)
        item = dict(symbol=sym, rel_volume=round(rv, 1), first_high=round(hi, 2), stop=mid, last=round(today[-1][4], 2))
        if hit:
            buy, risk = hit[4], hit[4] - mid
            if risk <= 0.001 * buy:
                continue
            sh = math.floor(min(lim["max_loss"] / risk, lim["pos_cap"] / buy))
            if sh < 1:
                continue
            spy_now = spy_at.get(t5(hit))
            item.update(t=t5(hit), buy=round(buy, 2), risk=round(risk, 4), shares=sh, max_loss=round(sh * risk, 2),
                        sell_part_at=round(buy + risk, 2), target=round(buy + 2 * risk, 2),
                        spy_ok=bool(spy_now is not None and spy_now > spy_open))
            signals.append(item)
        elif now.time() < LAST_BUY:
            watch.append(item)
    signals.sort(key=lambda x: (x["t"], -x["rel_volume"]))
    watch.sort(key=lambda x: -x["rel_volume"])
    return dict(phase="live", spy=dict(open=spy_open, last=spy[-1][4], up=spy[-1][4] > spy_open), signals=signals, watch=watch,
                bars=bars, skipped=skipped)


def simulate(sig, bars, now):
    """Walk the bars after the Buy: stop first inside a bar (cautious), then Sell part at 1R, then Sell at 2R, else 11:55."""
    buy, stop, sh = sig["buy"], sig["stop"], sig["shares"]
    half = sh // 2 if sh >= 2 else 0
    left, cash, part_t, stop_now, how, end_t, last = sh, 0.0, None, stop, None, None, buy
    for b in [b for b in bars if b[0] >= sig["t"]]:
        last = b[4]
        if b[3] <= stop_now:
            cash += left * stop_now * (1 - COST); left = 0; how = "stop" if part_t is None else "stop at buy price"; end_t = t5(b); break
        if part_t is None and b[2] >= sig["sell_part_at"]:
            if half:
                cash += half * sig["sell_part_at"] * (1 - COST); left -= half
            part_t, stop_now = t5(b), buy
        if b[2] >= sig["target"]:
            cash += left * sig["target"] * (1 - COST); left = 0; how = "target 2R"; end_t = t5(b); break
        if t5(b).time() >= SELL_BY:
            cash += left * b[4] * (1 - COST); left = 0; how = "11:55 close-out"; end_t = t5(b); break
    cost_in = sh * buy * (1 + COST)
    if left:  # still open at `now`
        val = cash + left * last
        return dict(status="open", left=left, stop_now=stop_now, part_t=part_t, end_t=None, how=None,
                    pnl=round(val - cost_in, 2), last=round(last, 2), sell_price=None)
    sell_avg = cash / sh
    return dict(status="closed", left=0, stop_now=stop_now, part_t=part_t, end_t=end_t, how=how,
                pnl=round(cash - cost_in, 2), last=round(last, 2), sell_price=round(sell_avg, 2))


def run_day(day, now, symbols):
    cap, _ = capital_on(day)
    lim = limits(cap)
    s = session(day, now, lim, symbols)
    if s is None:
        return None
    out = dict(date=str(day), as_of_ny=now.strftime("%Y-%m-%d %H:%M"), limits=lim, phase=s["phase"], spy=s["spy"],
               trades=[], pick=None, also=[], watch=[], no_trade_reason=None)
    if s["phase"] == "pre":
        return out
    trades, free_at, losers, day_pnl = [], None, 0, 0.0
    for sig in s["signals"]:
        if len(trades) >= 2 or losers >= 2 or day_pnl <= -lim["day_stop"]:
            break
        if not sig["spy_ok"] or (free_at is not None and sig["t"] < free_at):
            continue
        if trades and trades[-1]["status"] == "open":
            break
        sim = simulate(sig, s["bars"][sig["symbol"]], now)
        tr = dict(sig, **sim)
        trades.append(tr)
        if sim["status"] == "closed":
            free_at = sim["end_t"]; day_pnl += sim["pnl"]; losers += sim["pnl"] < 0
    taken = {t["symbol"] for t in trades}
    open_now = any(t["status"] == "open" for t in trades)
    can_buy = now.time() < LAST_BUY and not open_now and len(trades) < 2 and losers < 2 and day_pnl > -lim["day_stop"] and s["spy"]["up"]
    still = [g for g in s["signals"] if g["symbol"] not in taken and g["last"] < g["sell_part_at"] and g["last"] > g["stop"]]
    pick = still[0] if (can_buy and still) else None

    def pub(x):
        y = {k: v for k, v in x.items() if k not in ("t", "part_t", "end_t")}
        if "t" in x:
            y.update(buy_time_ny=hm(x["t"]), buy_time_sgt=sgt(x["t"]))
        if x.get("part_t"):
            y.update(sell_part_time_ny=hm(x["part_t"]))
        if x.get("end_t"):
            y.update(sell_time_ny=hm(x["end_t"]), sell_time_sgt=sgt(x["end_t"]))
        if "risk" in x and x.get("pnl") is not None:
            y["r"] = round(x["pnl"] / (x["shares"] * x["risk"]), 2) if x["risk"] else 0
        return y

    out.update(trades=[pub(t) for t in trades], pick=pub(pick) if pick else None,
               also=[pub(g) for g in still if g is not pick][:5], watch=s["watch"][:12], day_pnl=round(sum(t["pnl"] for t in trades), 2),
               losers=losers, skipped=len(s["skipped"]))
    if not trades and not pick:
        if not s["spy"]["up"] and now.time() < LAST_BUY:
            out["no_trade_reason"] = "SPY is below its 9:30 open, so no buys right now."
        elif now.time() >= LAST_BUY:
            out["no_trade_reason"] = "No stock met all five Buy rules before 11:00 AM New York." if not s["signals"] else "Stocks broke out, but not while SPY was above its open."
        else:
            out["no_trade_reason"] = "No breakout yet. Watch the list below."
    out["phase"] = "done" if now.time() >= SELL_BY and not open_now else "live"
    return out


def save_ledger(day_out):
    path = os.path.join(DT, "trades.csv")
    rows = list(csv.DictReader(open(path))) if os.path.exists(path) else []
    rows = [r for r in rows if r["date"] != day_out["date"]]
    for i, t in enumerate(day_out["trades"], 1):
        rows.append(dict(date=day_out["date"], n=i, symbol=t["symbol"], shares=t["shares"], buy_time_ny=t.get("buy_time_ny"),
                         buy=t["buy"], stop=t["stop"], sell_part_at=t["sell_part_at"], target=t["target"], risk=t["risk"],
                         sell_part_time_ny=t.get("sell_part_time_ny", ""), sell_time_ny=t.get("sell_time_ny", ""),
                         sell_price=t.get("sell_price") or "", how=t.get("how") or "", pnl=t["pnl"], r=t.get("r"),
                         status=t["status"], capital=day_out["limits"]["capital"]))
    rows.sort(key=lambda r: (r["date"], int(r["n"])))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS); w.writeheader(); w.writerows(rows)
    days_path = os.path.join(DT, "sessions.csv")
    ds = list(csv.DictReader(open(days_path))) if os.path.exists(days_path) else []
    ds = [r for r in ds if r["date"] != day_out["date"]]
    ds.append(dict(date=day_out["date"], trades=len(day_out["trades"]), pnl=day_out.get("day_pnl", 0), reason=day_out.get("no_trade_reason") or ""))
    ds.sort(key=lambda r: r["date"])
    with open(days_path, "w", newline="") as f:
        w = csv.DictWriter(f, ["date", "trades", "pnl", "reason"]); w.writeheader(); w.writerows(ds)


def summary():
    tr = list(csv.DictReader(open(os.path.join(DT, "trades.csv")))) if os.path.exists(os.path.join(DT, "trades.csv")) else []
    ds = list(csv.DictReader(open(os.path.join(DT, "sessions.csv")))) if os.path.exists(os.path.join(DT, "sessions.csv")) else []
    today_ny = dt.datetime.now(NY).date()
    cap, cap_rows = capital_on(today_ny)
    lim = limits(cap)
    closed = [t for t in tr if t["status"] == "closed"]
    pnl = [float(t["pnl"]) for t in closed]
    rs = [float(t["r"]) for t in closed if t["r"] not in ("", None)]
    wins, losses = [p for p in pnl if p > 0], [p for p in pnl if p < 0]
    net = sum(pnl)
    start = float(cap_rows[0]["capital"]) if cap_rows else cap
    curve, run = [], 0.0
    for d in ds:
        run += float(d["pnl"] or 0)
        curve.append(dict(date=d["date"], pnl=float(d["pnl"] or 0), cum=round(run, 2), trades=int(d["trades"])))
    n = len(closed)
    avg_r = sum(rs) / len(rs) if rs else None
    # cash-out and stop checks (playbook: daily stop, review at 40 trades; account stop and profit withdrawal are suggested defaults)
    checks = [
        dict(key="day", title="Stop for the day", rule=f"After 2 losing trades, or once down ${lim['day_stop']:.0f} in a day.", status="ok"),
        dict(key="account", title="Stop trading", rule=f"If the paper account is down ${cap * 0.2:.0f} (20% of your capital) in total. Pause and review before going on.",
             status="hit" if net <= -cap * 0.2 else "near" if net <= -cap * 0.1 else "ok", value=round(net, 2)),
        dict(key="profit", title="Take profit out", rule=f"Each time the account is up ${cap * 0.1:.0f} (10% of capital), move that profit to your long-term plan.",
             status="hit" if net >= cap * 0.1 else "ok", value=round(net, 2)),
        dict(key="review", title="Decide at 40 trades", rule="Keep going only if the average trade is above +0.1R and the account is up. Otherwise stop. Go to real money only after that.",
             status="hit" if n >= 40 and (avg_r is None or avg_r <= 0.1 or net <= 0) else "pass" if n >= 40 else "ok", value=n),
    ]
    return dict(generated=dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), limits=lim, start_capital=start,
                capital_log=cap_rows, trades=n, open=len([t for t in tr if t["status"] == "open"]), wins=len(wins), losses=len(losses),
                win_rate=len(wins) / n if n else None, gross_profit=round(sum(wins), 2), gross_loss=round(sum(losses), 2), net=round(net, 2),
                avg_r=avg_r, best=max(pnl) if pnl else None, worst=min(pnl) if pnl else None, account=round(start + net, 2),
                sessions=len(ds), sessions_traded=len([d for d in ds if int(d["trades"])]), curve=curve, checks=checks,
                ledger=list(reversed(tr))[:60])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date"); ap.add_argument("--now"); ap.add_argument("--summary-only", action="store_true"); ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    if not a.summary_only:
        now = dt.datetime.strptime(a.now, "%Y-%m-%d %H:%M").replace(tzinfo=NY) if a.now else dt.datetime.now(NY)
        if a.date and not a.now:
            now = dt.datetime.combine(dt.date.fromisoformat(a.date), dt.time(16, 0), NY)
        day = now.date()
        if now.weekday() < 5 and dt.time(9, 35) <= now.time():
            syms = open(os.path.join(DT, "liquid_symbols.txt")).read().split()
            res = run_day(day, now, syms)
            if res is None:
                print("No session for", day)
            else:
                if not a.dry:
                    json.dump(res, open(os.path.join(OUT, "today.json"), "w"), default=str, indent=1)
                    if res["phase"] != "pre":
                        save_ledger(res)
                print(json.dumps({k: res[k] for k in ("date", "phase", "pick", "no_trade_reason", "day_pnl") if k in res}, default=str))
                for t in res["trades"]:
                    print(" trade", t["symbol"], t["buy_time_ny"], t["buy"], t["status"], t.get("how"), t["pnl"], t.get("r"))
        else:
            print("Outside the session window:", now)
    if not a.dry:
        json.dump(summary(), open(os.path.join(OUT, "summary.json"), "w"), default=str)
        if not os.path.exists(os.path.join(OUT, "today.json")):
            json.dump(dict(date=None, phase="none"), open(os.path.join(OUT, "today.json"), "w"))


if __name__ == "__main__":
    main()
